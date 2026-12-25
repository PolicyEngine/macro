# validation/figures

Generating script for the fourteen inline SVG evidence charts on the model
validation pages, in the same spirit as the papers' `papers/*/figures/*.py`
scripts.

There is no `/validation/` page: it was absorbed into `/models#validation`, and
each chart now lives inline on the validation subtab of the model it is evidence
for (the exception is `pe-costing`, which sits on the microsimulation overview).
The owning page for each chart is the third field of `BUILDERS` in
`make_charts.py`.

## Regenerate

```sh
python3 validation/figures/make_charts.py
```

This rewrites each `<svg class="vchart" data-chart="...">` block in place on its
owning page, keyed by the `data-chart` attribute. Stdlib only — no dependencies.
To assert in CI that no page has drifted from its sources:

```sh
python3 validation/figures/make_charts.py --check   # exits 1 if stale
```

## Why hand-emitted SVG rather than matplotlib

The rest of the project renders figures with matplotlib, but these charts have two
constraints the papers' figures do not:

1. **They must stay inline in the HTML.** The site ships no third-party JS and no
   external assets; a `.svg` or `.png` file next to the page would be a new
   external request.
2. **They must retheme for light/dark.** Every fill and stroke is a `vc-*` class
   defined in `style.css`, which resolves the site's CSS custom properties. A
   matplotlib export bakes in literal colour values and would need to be
   post-processed to strip them on every regeneration.

Emitting the markup directly satisfies both and keeps the script small enough to
audit line by line, which is the point of the page.

## Where the numbers come from

| Chart (`data-chart`) | Owning page | Plots |
| --- | --- | --- |
| `pe-costing` | `pe/index.html` | 1pp basic-rate rise: PolicyEngine static costing vs HMRC ready reckoner (the same two groups as `obr-reform`, framed as the microsimulation's own independent check) |
| `obr-anchored` | `obr/validation` | Quarterly % deviation of the anchored emulator from the March-2026 EFO, 2025Q1–2027Q4, for real GDP and consumption |
| `obr-reform` | `obr/validation` | 1pp basic-rate rise: PolicyEngine static costing vs HMRC ready reckoner, 2026–27 and 2028–29 |
| `obr-computed-share` | `obr/validation` | Two stacked bars separating scorecard variables the model actually computes from passthroughs held at the OBR published value |
| `obr-freerun` | `obr/validation` | Free-running vs anchored emulator real GDP levels against the EFO path |
| `obr-outturn` | `obr/validation` | Grouped bars: quarter-on-quarter real GDP growth from the emulator, the EFO, and the ONS outturn |
| `svar-fevd` | `svar/validation` | Global-shock FEVD shares at the 1-year horizon, ours vs the paper, for UK GDP and CPI |
| `svar-fan` | `svar/validation` | Median and 68% forecast fans from the frozen 2024Q2 edge for UK GDP and CPI, with ONS outturns overlaid |
| `svar-coverage` | `svar/validation` | Empirical 68/90% band coverage across 50 rolling origins, by horizon |
| `svar-skill-all` | `svar/validation` | Rolling-origin RMSE ratios vs the benchmark for every variable–horizon pair, with significance |
| `svar-winrate` | `svar/validation` | Per-horizon counts of variables where the SVAR beats the benchmark, split by significance |
| `frbus-residuals` | `frb-us/validation` | Max absolute residuals against the Fed's `pyfrbus`, log scale |
| `hank-targets` | `us-hank/validation` | Hosted two-asset steady state against the ABRS (2021) published calibration targets |
| `define-emissions` | `define/validation` | S1 baseline total UK emissions at the manual's benchmark years: the cached pinned run of upstream commit `846081a` against the manual's published Table 4 |

The table below is written by `make_charts.py` from its `SOURCES`, which also writes
the source line under each chart. `--check` fails if either is out of date. A file in
a model repository is linked at the commit in `integration/pyproject.toml`: after a
re-pin, check that it still holds the plotted numbers.

<!-- chart-sources:begin -->
| Chart | Files here | File in the model repository, at the pin |
| --- | --- | --- |
| `pe-costing` | `papers/pe-microsim/figures/basic_rate_costing.json`, `validation/figures/chart_data.json` | none |
| `obr-anchored` | `papers/obr-macro/figures/fig_anchored_data.csv` | `obr-macroeconomic-model`: `results/site_figures.json` |
| `obr-reform` | `papers/pe-microsim/figures/basic_rate_costing.json`, `validation/figures/chart_data.json` | none |
| `obr-computed-share` | `validation/figures/chart_data.json` | `obr-macroeconomic-model`: `docs/calibration_scorecard.md` |
| `obr-freerun` | `papers/obr-macro/figures/fig_free_running_data.csv`, `papers/obr-macro/figures/fig_anchored_data.csv` | `obr-macroeconomic-model`: `docs/calibration_scorecard.md` |
| `obr-outturn` | `papers/obr-macro/figures/fig_outturn_data.csv`, `data/vintages/ons/uk_gdp_cvm/2026-11-16.json`, `validation/figures/chart_data.json` | none |
| `svar-fevd` | `evaluation/sources/boe-svar.json`, `evaluation/sources/boe-svar/summary.md`, `papers/boe-svar/figures/figure_numbers.json` | `boe-var-model`: `results/summary.md` |
| `svar-fan` | `papers/boe-svar/figures/figure_numbers.json`, `papers/boe-svar/figures/make_figures.py` | none |
| `svar-coverage` | `evaluation/sources/boe-svar/coverage_evaluation.json` | `boe-var-model`: `results/coverage_evaluation.json` |
| `svar-skill-all` | `evaluation/sources/boe-svar/rolling_evaluation.json` | `boe-var-model`: `results/rolling_evaluation.json` |
| `svar-winrate` | `evaluation/sources/boe-svar/rolling_evaluation.json` | `boe-var-model`: `results/rolling_evaluation.json` |
| `frbus-residuals` | `validation/figures/chart_data.json` | `us-frb-model`: `VALIDATION.md` |
| `hank-targets` | `papers/us-hank/figures/replication.json` | `us-hank-model`: `docs/VALIDATION.md` |
| `define-emissions` | `validation/figures/data/define_emissions_divergence.csv`, `validation/figures/chart_data.json` | none |
<!-- chart-sources:end -->

Most charts read committed machine-readable data directly. The others plot
numbers that exist in the project only as LaTeX table cells; those are
transcribed into `chart_data.json` with a per-value source pointer. **Do not edit
a value in `chart_data.json` without changing the cited source** — the file is a
transcription, not an input.

Deriving `obr-anchored`'s deviations from the CSV rather than transcribing them
also gives a free cross-check: on the March 2026 vintage the computed values
reproduced the four selected quarters in the paper's comparison table (+0.05%, −0.16%, +0.19%, +0.32% on GDP)
and the MAPEs quoted in the page prose (0.24% GDP, 0.40% consumption over
2025Q1–2027Q4 on the October 2026 vintage; the paper's tables preserve the
November 2025 study's 0.18%/0.29%).

## Accessibility

Each chart carries `role="img"` and `aria-labelledby` pointing at a `<title>`
(short name) and a `<desc>` (the plotted values in prose, generated from the same
data as the marks, so it cannot drift). Inline SVG is otherwise invisible to
assistive tech.
