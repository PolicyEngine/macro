#!/usr/bin/env python3
"""Write the BoE SVAR's published figures into the hand-written text that quotes them.

    python3 tools/svar_numbers.py          rewrite the pages and data files
    python3 tools/svar_numbers.py --check  exit 1 if any quoted figure is out of date
    python3 tools/svar_numbers.py --facts  print every figure and its value

The figures are worked out from the copies of the model's result files in
``evaluation/sources/boe-svar/``, which ``evaluation/pull_sources.py boe-svar``
takes at the pinned commit. ``PLACES`` lists the sentences. ``{name}`` marks the
number that this script owns; the words around it stay hand-written, and the
script stops if it cannot find them.

It changes numbers, not judgements. "Pass", "about 15pp short", "second of
three" and the like are checked by ``judgements()``: when the numbers stop
supporting one, the script names it and a person rewrites the sentence.

Figures from the hosted run (accepted draws at the default, the canary, the
shock probabilities) are not in the model repository's results. They come from
``papers/boe-svar/figures/{latest_shocks,draw_count_comparison}.json``.
Stdlib only.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "evaluation" / "sources" / "boe-svar"
CALIBRATION = ROOT / "forecasts" / "band_calibration.json"
NUMBER = r"\d[\d,]*(?:\.\d+)?"

VARIABLES = [("bank_rate", "Bank Rate"), ("cpisa", "UK CPI (level)"), ("world_cpi", "World CPI (level)"),
             ("oil_price", "Oil price"), ("cpi_energy", "CPI energy"), ("uk_gdp", "UK real GDP (level)"),
             ("world_gdp", "World GDP (level)"), ("eri", "Exchange rate")]
SHORT_NAMES = {"bank_rate": "Bank Rate", "cpisa": "UK CPI", "world_cpi": "world CPI", "oil_price": "oil price",
               "cpi_energy": "CPI energy", "uk_gdp": "UK GDP", "world_gdp": "world GDP", "eri": "exchange rate"}


def load(name: str) -> dict:
    return json.loads((SOURCES / name).read_text())


def pct(share: float, digits: int = 0) -> str:
    return f"{100 * share:.{digits}f}"


def summary(folder: Path = SOURCES) -> dict:
    """The variance shares and the run's draws, from the model's summary.md."""
    text = (folder / "summary.md").read_text()
    out: dict = {}
    draws = re.search(r"Posterior draws: (\d+); accepted identified draws: (\d+) "
                      r"\(acceptance rate ([\d.]+)%\).*?seed: (\d+)", text)
    out["draws"], out["accepted"], out["rate"], out["seed"] = draws.groups()
    out["ess"] = re.search(r"\(ESS\): (\d+\.\d+)", text).group(1)
    band = r"\[([\d.]+)%, ([\d.]+)%\]"
    for var, group, mean, lo, hi in re.findall(
            rf"^\| UK (GDP|CPI) \| (global|domestic|unidentified) \| ([\d.]+)% \| [\d.]+% \| {band} \|", text, re.M):
        out[f"{var.lower()}_{group}"] = (mean, lo, hi)
    head = re.search(r"^\| Variable \| World demand \|.*$", text, re.M).group(0)
    names = [cell.strip() for cell in head.strip("|").split("|")][1:]
    for label, key in (("UK GDP", "gdp"), ("UK CPISA", "cpi")):
        # The one-year table is the last with this first cell.
        row = re.findall(rf"^\| {label} \| ((?:[\d.]+ \| )*[\d.]+) \|$", text, re.M)[-1].split(" | ")
        out[key] = dict(zip(names, row, strict=True))
    return out


def rate_shock() -> dict[str, float]:
    """The policy-rate shock, scaled to 25bp on Bank Rate on impact."""
    shock = load("irf_reference.json")["irf"]["uk_monpol"]
    rate, gdp, cpi = (shock[v]["median"] for v in ("bank_rate", "uk_gdp", "cpisa"))
    scale = 25 / rate[0]
    area = scale * sum(rate[:9]) / 100
    low, high = 0.2, 0.35  # Bank of England (1999), % of GDP for 1pp held four quarters
    per_100 = -4 * scale * gdp[8]
    per_ppq = -scale * gdp[8] / area
    return {
        "sd_bp": rate[0], "sd_gdp_0": -gdp[0], "sd_gdp_8": -gdp[8], "sd_gdp_20": -gdp[20],
        "sd_cpi_20": -cpi[20], "sd_rate_20": rate[20],
        "gdp_0": -scale * gdp[0], "gdp_8": -scale * gdp[8], "cpi_20": -scale * cpi[20],
        "gdp_100": per_100, "cpi_100": -4 * scale * cpi[20],
        "rate_12": scale * rate[12] / 100, "area": area, "per_ppq": per_ppq,
        "times_lo": per_100 / high, "times_hi": per_100 / low,
        "ppq_lo": per_ppq / (high / 4), "ppq_hi": per_ppq / (low / 4),
    }


def _mean(cells: dict) -> float:
    return sum(cells.values()) / len(cells)


def facts() -> dict[str, str]:
    s, r = summary(), rate_shock()
    out = {
        "draws": f"{int(s['draws']):,}", "accepted": s["accepted"], "rate": s["rate"], "ess": s["ess"],
    }
    for var in ("gdp", "cpi"):
        for group in ("global", "domestic"):
            mean, lo, hi = s[f"{var}_{group}"]
            out |= {f"{var}_{group}": mean, f"{var}_{group}_lo": lo, f"{var}_{group}_hi": hi}
        out[f"{var}_identified"] = f"{100 - float(s[f'{var}_unidentified'][0]):.1f}"
        out |= {f"{var}_mp": s[var]["UK mon. pol."], f"{var}_supply": s[var]["UK supply"],
                f"{var}_demand": s[var]["UK demand"]}
        out[f"{var}_half"] = f"{(float(out[f'{var}_global_hi']) - float(out[f'{var}_global_lo'])) / 2:.0f}"
    out["gdp_gap"] = f"{abs(float(out['gdp_global']) - 40):.1f}"
    out["cpi_gap"] = f"{abs(float(out['cpi_global']) - 50):.1f}"
    out["cpi_gap_0"] = f"{abs(float(out['cpi_global']) - 50):.0f}"
    out["cpi_dom_short"] = f"{40 - float(out['cpi_domestic']):.0f}"

    digits = {"sd_bp": 1, "area": 1, "gdp_100": 1, "cpi_100": 1, "times_lo": 0, "times_hi": 0,
              "ppq_lo": 0, "ppq_hi": 0, "sd_rate_20": 0}
    out |= {f"mp_{k}": f"{v:.{digits.get(k, 2)}f}" for k, v in r.items()}
    out["mp_sd_bp_0"] = f"{r['sd_bp']:.0f}"

    paper = (SOURCES / "irf_vs_paper.md").read_text()
    out["irf_in90"] = re.search(r"inside the 90% set at (\d+)%", paper).group(1)
    out["irf_points"] = f"{int(re.search(r'Across (\d+) points', paper).group(1)):,}"
    impact = re.search(r"lie between ([\d.]+) and ([\d.]+); the other", paper)
    # The wording ("Twenty-two of them", one outlier) can change with the run.
    out["irf_lo"], out["irf_hi"] = impact.groups() if impact else ("0", "0")

    coverage = load("coverage_evaluation.json")
    published = coverage["production_spec"]
    head, yoy = coverage["coverage"], published["coverage_yoy"]
    out["cov68_h1"], out["cov68_h8"] = (pct(_mean(head["68"][h])) for h in ("h1", "h8"))
    out["pub68_h1"], out["pub68_h8"] = (pct(_mean(published["coverage"]["68"][h])) for h in ("h1", "h8"))
    out["pub68_h8_yoy"] = pct(_mean(yoy["68"]["h8"]))
    out["cpi90_h1"], out["cpi90_h8"] = (pct(yoy["90"][h]["cpisa"]) for h in ("h1", "h8"))
    held = coverage["calibration_holdout"]
    out["held_raw"] = pct(held["production_spec"]["90"]["raw"]["mean"])
    out["held_k"] = pct(held["production_spec"]["90"]["rolling_origin_calibrated"]["mean"], 1)
    out["held_k_yoy"] = pct(held["production_spec_yoy"]["90"]["rolling_origin_calibrated"]["mean"], 1)
    out["held_conformal"] = pct(coverage["conformal_calibration"]["production_spec"]["90"]["conformal"]["mean"], 1)
    volatility = load("covid_volatility_evaluation.json")
    scaled = volatility["specs"]["lp_scaling"]
    out["lp_held"] = pct(scaled["coverage_scored_origins"]["90"]["mean"], 1)
    out["lp_all"] = pct(scaled["coverage_all_origins"]["90"]["mean"], 1)
    roots = volatility["explosive_draws"]["covid_dummies"]
    out["root_share"] = pct(roots["share_max_root_gt_1"], 1)
    out["root_median"] = f"{roots['median_max_root']:.3f}"

    rolling = load("rolling_evaluation.json")
    out["min_q"] = f"{rolling['multiplicity']['headline']['drift']['min_q']:.2f}"
    for spec, block in (("eval", rolling), ("pub", rolling["production_spec"])):
        rows = {h["horizon"]: h for h in block["horizons"]}
        for h in (1, 8):
            for var in ("bank_rate", "cpisa", "uk_gdp", "world_cpi", "world_gdp"):
                out[f"{spec}_{var}_{h}"] = f"{rows[h]['relative_rmse_vs_drift_by_variable'][var]:.2f}"
                out[f"{spec}_{var}_{h}_nc"] = f"{rows[h]['relative_rmse_by_variable'][var]:.2f}"
        p = [row["dm_pvalue_vs_drift_by_variable"]["uk_gdp"] for row in rows.values()]
        out[f"{spec}_gdp_p_lo"], out[f"{spec}_gdp_p_hi"] = f"{min(p):.2f}", f"{max(p):.2f}"
        out[f"{spec}_q_nc"] = f"{rolling['multiplicity'][{'eval': 'headline', 'pub': 'production_spec'}[spec]]['random_walk']['min_q']:.3f}"
    rows = {h["horizon"]: h for h in rolling["horizons"]}
    out["min_p"] = f"{min(v for h in rows.values() for v in h['dm_pvalue_vs_drift_by_variable'].values()):.3f}"
    out["exc_gdp_nc"] = f"{rows[1]['relative_rmse_ex_covid_by_variable']['uk_gdp']:.2f}"
    out["exc_gdp_drift"] = f"{rows[1]['relative_rmse_vs_drift_ex_covid_by_variable']['uk_gdp']:.2f}"
    worst = [v for h in rows.values() for v in h["worst_origin_mse_share"]["drift"].values()]
    out["ar1_worst"] = pct(rows[8]["worst_origin_mse_share"]["ar1"]["uk_gdp"], 1)

    seeds = load("global_share_seeds.json")["runs"]["pull_request"]["shares"]
    out["seeds_gdp"], out["seeds_cpi"] = (pct(seeds[v]["mean"]["average"], 1) for v in ("uk_gdp", "uk_cpi"))
    out["seeds_cpi_old"] = pct(seeds["uk_cpi"]["medians"]["average"], 1)
    out["seeds_cpi_old_0"] = pct(seeds["uk_cpi"]["medians"]["average"])
    many = {row["name"]: row for row in load("data_vintage_comparison.json")["rows"]}
    out["many_cpi"] = f"{many['UK CPI: global']['new']:.1f}"
    out["many_mp"] = f"{many['UK GDP: UK monetary policy']['new']:.1f}"
    out["many_demand"] = f"{many['UK GDP: UK demand']['new']:.1f}"

    satellite = load("unemployment_satellite_validation.json")
    ex, every = (satellite["band_coverage"][k] for k in ("ex_covid_targets", "all_targets"))
    for name, block, kind in (("old", ex, "gdp_only"), ("new", ex, "joint"), ("newall", every, "joint")):
        cells = {lv: [block[kind][lv][f"h{h}"]["coverage"] for h in range(1, 5)] for lv in ("68", "90")}
        for lv, values in cells.items():
            out |= {f"sat_{name}_{lv}_lo": pct(min(values)), f"sat_{name}_{lv}_hi": pct(max(values))}
            out |= {f"sat_{name}_{lv}_{h}": pct(v) for h, v in enumerate(values, 1)}
    ratios = [h["ratio_vs_rw"]["svar"] for h in satellite["ex_covid_targets"][:4]]
    out["sat_lo"], out["sat_hi"] = f"{min(ratios):.2f}", f"{max(ratios):.2f}"
    ratios = [h["ratio_vs_rw"]["svar"] for h in satellite["all_targets"][:4]]
    out["sat_all_1"] = f"{ratios[0]:.2f}"
    out["sat_all_lo"], out["sat_all_hi"] = f"{min(ratios[1:]):.2f}", f"{max(ratios[1:]):.2f}"
    out["over_35"] = str(sum(v > 0.35 for v in worst))
    out["worst_drift"] = pct(max(worst))
    return out


V, M, I = "svar/validation/index.html", "svar/methodology/index.html", "svar/index.html"
C = "models/compare/results.json"

# (file, sentence, how many times it appears). ``{name}`` is a number from facts().
PLACES = [
    # /svar
    (I, "of CPI variance about {cpi_gap_0}pp above its figure", 1),
    (I, "the domestic share of CPI variance about {cpi_dom_short}pp short", 1),
    (I, '<span class="proof-num">{gdp_global}% (68% band {gdp_global_lo}&ndash;{gdp_global_hi})</span>', 1),
    (I, "holds {cpi90_h1}% at one quarter, {cpi90_h8}% at eight</small></span>"
        '<span class="proof-num">{cpi90_h1}% &rarr; {cpi90_h8}%</span>', 1),
    (I, "global share of CPI variance about {cpi_gap_0}pp above the paper, with a wide band; "
        "domestic CPI share about {cpi_dom_short}pp short", 1),
    # /svar/methodology
    (M, 'font-weight="600">{accepted} accepted ({rate}%)</text>', 1),
    (M, 'font-weight="600">ESS {ess}</text>', 1),
    (M, "{draws} draws &rarr; {accepted} accepted ({rate}%)", 2),
    (M, '<div class="meth-eq-body">{ess} (importance-weighted)</div>', 2),
    # /svar/validation: scorecard
    (V, '~40%, 4 quarters</td><td class="sc-num">{gdp_global}% (68% band {gdp_global_lo}&ndash;{gdp_global_hi})</td>', 1),
    (V, 'so a mean {cpi_gap}pp away is weak evidence</td><td class="sc-num">{cpi_global}% (68% band {cpi_global_lo}&ndash;{cpi_global_hi})</td>', 1),
    (V, '<td class="sc-num">{gdp_domestic}% / {cpi_domestic}%, CPI about {cpi_dom_short}pp short; monetary policy '
        "{gdp_mp}% of GDP variance", 1),
    (V, "0 of 64 survive adjustment (smallest q {min_q})", 1),
    (V, "68% band {cov68_h1}% &rarr; {cov68_h8}%; UK CPI 90% band {cpi90_h1}% &rarr; {cpi90_h8}%", 1),
    (V, "about {mp_gdp_100}% of GDP per 100bp at h = 8", 1),
    # test 1
    (V, "GDP share {gdp_global}% vs ~40%; CPI {cpi_global}% vs ~50%", 1),
    (V, '<strong>{gdp_global}%</strong> <span class="mono">[{gdp_global_lo}, {gdp_global_hi}]</span> 68%</td>', 1),
    (V, '<strong>{cpi_global}%</strong> <span class="mono">[{cpi_global_lo}, {cpi_global_hi}]</span> 68%; '
        "{cpi_gap}pp above the paper on the mean", 1),
    (V, "<td>{gdp_domestic}% / {cpi_domestic}%; the CPI share is about {cpi_dom_short}pp short", 1),
    (V, "<td>{gdp_identified}% / {cpi_identified}%</td>", 1),
    (V, "inside this run&rsquo;s 90% set at {irf_in90}% of {irf_points} points; on impact this run is {irf_lo} to "
        "{irf_hi} times the paper", 1),
    (V, "Bank Rate is still {mp_sd_rate_20}bp higher (paper 1bp) and UK CPI {mp_sd_cpi_20}% lower", 1),
    (V, "the production run ({draws} posterior draws, {accepted} accepted, ESS {ess};", 1),
    (V, "about &plusmn;{gdp_half}pp wide for GDP and &plusmn;{cpi_half}pp for CPI", 1),
    (V, "so neither the {gdp_gap}pp GDP gap nor the {cpi_gap}pp CPI gap", 1),
    (V, "Over 192 seeds it gives {seeds_cpi}% for UK CPI and {seeds_gdp}% for UK GDP", 1),
    # test 3
    (V, "68% band covers {cov68_h1}% at h=1, {cov68_h8}% at h=8", 1),
    (V, "-covers at one quarter ({cov68_h1}%)", 1),
    (V, "<dt>68% band, h=1</dt><dd>{cov68_h1}%", 1),
    (V, "<dt>68% band, h=8</dt><dd>{cov68_h8}%</dd>", 1),
    (V, "{pub68_h1}% at one quarter and {pub68_h8}% at eight, or {pub68_h8_yoy}% at eight scored on", 1),
    (V, "same specification and basis: {cpi90_h1}% at one quarter, {cpi90_h8}% at eight", 1),
    (V, "RMSE relative to no-change {sat_lo}&ndash;{sat_hi} excluding the Covid quarters, not significant; on all 73 "
        "targets {sat_all_1} at h=1, then {sat_all_lo}&ndash;{sat_all_hi}.", 1),
    (V, "{sat_old_68_lo}&ndash;{sat_old_68_hi}% of outturns inside the 68% band, "
        "{sat_old_90_lo}&ndash;{sat_old_90_hi}% inside the 90% band", 1),
    (V, "{sat_new_68_lo}&ndash;{sat_new_68_hi}% at 68%, below nominal at every horizon; {sat_new_90_1}%, "
        "{sat_new_90_2}%, {sat_new_90_3}% and {sat_new_90_4}% at 90%", 1),
    (V, "On all 73 targets: {sat_newall_68_lo}&ndash;{sat_newall_68_hi}%, and {sat_newall_90_1}%, "
        "{sat_newall_90_2}%, {sat_newall_90_3}% and {sat_newall_90_4}%.", 1),
    # test 4
    (V, "UK CPI's {eval_cpisa_1_nc} at one quarter becomes <strong>{eval_cpisa_1}</strong>", 1),
    (V, "At eight quarters, {eval_cpisa_8_nc} becomes <strong>{eval_cpisa_8}</strong>", 1),
    (V, "world CPI one quarter ahead ({pub_world_cpi_1_nc} published, {eval_world_cpi_1_nc} evaluation run;", 1),
    (V, "UK GDP against drift goes <strong>{eval_uk_gdp_1} &rarr; {pub_uk_gdp_1}</strong>", 1),
    (V, "At eight quarters it goes <strong>{eval_uk_gdp_8} &rarr; {pub_uk_gdp_8}</strong>", 1),
    (V, "(p&nbsp;=&nbsp;{eval_gdp_p_lo}&ndash;{eval_gdp_p_hi} in the evaluation run; "
        "{pub_gdp_p_lo}&ndash;{pub_gdp_p_hi} in the published specification)", 1),
    (V, "horizons</strong>: {ar1_worst}% of its eight-step squared error", 1),
    (V, "in {over_35} of the 64 cells one origin contributes over 35% of the squared error, peaking at "
        "<strong>{worst_drift}% for", 1),
    (V, "UK GDP's {exc_gdp_nc} there is {exc_gdp_drift} against drift", 1),
    (V, "<dt>Bank Rate</dt><dd>{eval_bank_rate_1}, the lowest ratio</dd></div><div><dt>UK CPI</dt>"
        "<dd>{eval_cpisa_1} ({eval_cpisa_1_nc} vs no-change)</dd></div><div><dt>UK real GDP</dt>"
        "<dd>{eval_uk_gdp_1}</dd></div><div><dt>Smallest p</dt><dd>{min_p}, unadjusted</dd>", 1),
    (V, "has the lowest ratio, {eval_bank_rate_1} against a drifting random walk; it and world CPI at one quarter "
        "({eval_world_cpi_1})", 1),
    (V, "variable&times;horizon tests, both {min_p}.", 1),
    # limits
    (V, "monetary policy {gdp_mp}%, below UK supply ({gdp_supply}%). It is second of three in this run ({gdp_mp}% "
        "against UK demand {gdp_demand}%)", 1),
    (V, "UK CPI: UK supply {cpi_supply}%, UK demand {cpi_demand}%, monetary policy {cpi_mp}%.", 1),
    (V, "In {root_share}% of the 10,000 posterior draws", 1),
    (V, "the median is about {root_median}.", 1),
    (V, "the raw 90% band covers about {held_raw}% of outturns", 1),
    (V, "Per-horizon rescaling factors: {held_k}% ({held_k_yoy}% on year-on-year growth)", 1),
    (V, "Conformal factors: {held_conformal}% on the same", 1),
    (V, "volatility scaling: {lp_held}% on the same held-out origins ({lp_all}% over all 50)", 1),
    (V, "GDP is about {mp_gdp_8}% lower at h8 (posterior medians of the production run, scaled by its Bank Rate "
        "response of {mp_sd_bp}bp on impact", 1),
    (V, "Scaled linearly to 100bp that is about {mp_gdp_100}%,", 1),
    # /models/compare
    (C, "{draws} draws, seed 20260812, {accepted} accepted, effective sample size {ess})", 1),
    (C, "{draws} posterior draws, seed 20260812, {accepted} accepted, importance-weighted, effective sample size "
        "{ess} (results", 1),
    (C, "(one s.d. is about {mp_sd_bp_0}bp), scaled", 1),
    (C, "still +{mp_rate_12}pp at h = 12", 1),
    (C, "about {mp_area} pp-quarters over h = 0–8 per 25bp", 1),
    (C, '"value": -{mp_gdp_100},\n            "units": "% of GDP, at h = 8, scaled from −{mp_gdp_8}% per 25bp"', 1),
    (C, '"value": -{mp_cpi_100},\n            "units": "% on the CPI level at h = 20, scaled from −{mp_cpi_20}% per '
        '25bp"', 1),
    (C, "On impact (−{mp_gdp_0}% per 25bp), −{mp_gdp_8}% at h = 8;", 1),
    (C, '"gdp_per_ppq": {mp_per_ppq},\n          "verdict": "off",\n          "verdict_label": "Off, sign right"', 1),
    (C, "At h = 8 GDP is −{mp_gdp_100}% (scaled to 100bp)", 1),
    (C, "{mp_times_lo}–{mp_times_hi}× the peak, or {mp_ppq_lo}–{mp_ppq_hi}× per pp-quarter once", 1),
    (C, "{mp_times_lo}–{mp_times_hi}× the BoE peak; {mp_ppq_lo}–{mp_ppq_hi}× per pp-quarter", 1),
    (C, "the gap narrows from {mp_times_lo}–{mp_times_hi}× to {mp_ppq_lo}–{mp_ppq_hi}×", 1),
    (C, "raises Bank Rate {mp_sd_bp_0}bp on impact and lowers GDP by {mp_sd_gdp_0}% on impact and {mp_sd_gdp_8}% at "
        "h = 8", 1),
    (C, "{mp_sd_bp_0}bp in the replication)", 1),
    (C, "while the replication's persists: −{mp_sd_gdp_0}% on impact, −{mp_sd_gdp_8}% at two years and "
        "−{mp_sd_gdp_20}% at five", 1),
]


def ratio_table() -> str:
    """The body of the error-ratio table on /svar/validation, one row a variable."""
    rows = {h["horizon"]: h for h in load("rolling_evaluation.json")["horizons"]}
    star = '<abbr title="difference significant at 5% (Diebold-Mariano)">*</abbr>'
    out = []
    for key, label in VARIABLES:
        cells = []
        for h in (1, 2, 4, 8):
            ratio = rows[h]["relative_rmse_vs_drift_by_variable"][key]
            text = f"{ratio:.2f}"
            if rows[h]["dm_pvalue_vs_drift_by_variable"][key] < 0.05:
                text = (f"<strong>{text}</strong>" if ratio < 1 else text) + star
            cells.append(f'<td>{text}</td><td class="vc-note">{rows[h]["relative_rmse_by_variable"][key]:.2f}</td>')
        cells.append(f'<td class="vc-note">{rows[1]["relative_rmse_ex_covid_by_variable"][key]:.2f}</td>')
        out.append(f'                  <tr><th scope="row">{label}</th>{"".join(cells)}</tr>\n')
    return "".join(out)


TABLE_RE = re.compile(r'(?:                  <tr><th scope="row">(?:'
                      + "|".join(re.escape(label) for _, label in VARIABLES)
                      + r')</th><td>[^\n]*</tr>\n){8}')


def _fill(text: str, sentence: str, values: dict[str, str]) -> tuple[str, int]:
    parts = re.split(r"\{(\w+)\}", sentence)
    pattern = "".join(re.escape(p) if i % 2 == 0 else NUMBER for i, p in enumerate(parts))
    new = "".join(p if i % 2 == 0 else values[p] for i, p in enumerate(parts))
    return re.subn(pattern, lambda _m: new, text)


def rendered() -> tuple[dict[str, str], list[str]]:
    """(file -> text with every figure filled in, sentences that were not found)."""
    values, texts, missing = facts(), {}, []
    for rel, sentence, count in PLACES:
        text = texts.setdefault(rel, (ROOT / rel).read_text())
        texts[rel], found = _fill(text, sentence, values)
        if found != count:
            missing.append(f"{rel}: expected {count}, found {found}: {sentence}")
    texts[V], found = TABLE_RE.subn(lambda _m: ratio_table(), texts[V])
    if found != 1:
        missing.append(f"{V}: the error-ratio table was not found")

    rel = str(CALIBRATION.relative_to(ROOT))
    data = json.loads(CALIBRATION.read_text())
    coverage = load("coverage_evaluation.json")
    factors = coverage["band_scale_factors_yoy"]["production_spec"]
    data["k"] = {name: {level: {h: cells[data["series_mapping"][name]] for h, cells in factors[level].items()}
                        for level in ("68", "90")} for name in data["k"]}
    data["source"] |= {"revision": (SOURCES / "COMMIT").read_text().strip(), "code_version": coverage["code_version"],
                       "origins": coverage["origins"], "draws_per_origin": coverage["draws_per_origin"]}
    texts[rel] = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    return texts, missing


def judgements() -> list[str]:
    """Words on the pages that the numbers no longer support."""
    f = {k: float(v.replace(",", "")) for k, v in facts().items()}
    rolling = load("rolling_evaluation.json")
    first = {h["horizon"]: h for h in rolling["horizons"]}[1]
    ratios, p = first["relative_rmse_vs_drift_by_variable"], first["dm_pvalue_vs_drift_by_variable"]
    cover = load("coverage_evaluation.json")["coverage"]
    means = {lv: [_mean(cells) for cells in cover[lv].values()] for lv in ("68", "90")}
    checks = {
        "global share of GDP variance consistent with the paper: within 5pp of 40%": abs(f["gdp_global"] - 40) <= 5,
        "global share of CPI variance above the paper and within 5pp of 50%": 0 < f["cpi_global"] - 50 <= 5,
        "the paper's 40% and 50% are inside the 68% bands":
            f["gdp_global_lo"] < 40 < f["gdp_global_hi"] and f["cpi_global_lo"] < 50 < f["cpi_global_hi"],
        "monetary policy is second of three domestic shocks to GDP in this run":
            f["gdp_supply"] > f["gdp_mp"] > f["gdp_demand"],
        "for CPI: supply, then demand, then monetary policy": f["cpi_supply"] > f["cpi_demand"] > f["cpi_mp"],
        "no forecast beats the drifting random walk after adjustment":
            all(rolling["multiplicity"][b]["drift"]["n_q_below_0.10"] == 0 for b in ("headline", "production_spec")),
        "Bank Rate at one quarter has the lowest ratio":
            min(ratios, key=ratios.get) == "bank_rate"
            and all(ratios["bank_rate"] <= v for h in rolling["horizons"]
                    for v in h["relative_rmse_vs_drift_by_variable"].values()),
        "Bank Rate and world CPI at one quarter share the smallest p-value":
            f"{p['bank_rate']:.3f}" == f"{p['world_cpi']:.3f}" == f"{f['min_p']:.3f}",
        "one test in 64 beats no-change at 5% in each specification":
            all(rolling["multiplicity"][b]["random_walk"]["n_q_below_0.05"] == 1
                for b in ("headline", "production_spec")),
        "the 68% band over-covers at one quarter and not after": means["68"][0] > 0.68 >= max(means["68"][1:]) - 1e-9,
        "the 90% band under-covers at every horizon": max(means["90"]) < 0.9,
        "the response to a rate rise is above the Bank's range": f["mp_times_lo"] > 1,
        "about the same on impact and at h = 8, per 25bp": abs(f["mp_gdp_0"] - f["mp_gdp_8"]) <= 0.05,
        "the largest single-origin share is UK GDP at h=1":
            max(((v, h["horizon"], k) for h in rolling["horizons"]
                 for k, v in h["worst_origin_mse_share"]["drift"].items()))[1:] == (1, "uk_gdp"),
    }
    return [words for words, holds in checks.items() if not holds]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--facts", action="store_true")
    args = parser.parse_args()
    if args.facts:
        for key, value in facts().items():
            print(f"{key:24} {value}")
        return 0
    texts, problems = rendered()
    problems = [f"not found: {line}" for line in problems] + [f"no longer true: {line}" for line in judgements()]
    for rel, text in texts.items():
        if text == (ROOT / rel).read_text():
            continue
        if args.check:
            problems.append(f"out of date: {rel}; run python3 tools/svar_numbers.py")
        else:
            (ROOT / rel).write_text(text)
            print(f"rewrote {rel}")
    for line in problems:
        print(f"FAIL {line}", file=sys.stderr)
    if not problems:
        print("OK: the SVAR figures match the model's results")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
