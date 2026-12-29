# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project
follows [semantic versioning](https://semver.org/spec/v2.0.0.html).

The version below tracks the `policyengine-macro` package in `integration/`.
`CITATION.cff` and `integration/pyproject.toml` must agree with the topmost
heading here; `tests/test_repo_hygiene.py` asserts that they do.

## [Unreleased]

### Headline figures and their history move to the economy tracker

- **Topic pages (UK and US):** the "Where it stands" tiles and "How it moved" are gone. One line above the model view gives the reading the model is about (GDP growth, CPI inflation, unemployment, or the policy rate), with its vintage and a link to the [economy tracker](https://country-diagnostic.vercel.app/economy-tracker/uk). Public finances has the link only. UK rates also keeps the 5- and 20-year gilt yields, which the tracker does not show. Links to `#stands` still work.
- **`/economy` and `/economy/us`:** the "long view" charts are replaced by a link to the tracker. `#trends` and the old `/economy/trends` addresses still land there.
- **Unchanged:** the data store, the release digests, the forecasts and their scores, every page address and every JSON file. Core CPI, pay, vacancies, gilt yields, borrowing and debt are still stored, and each topic page still lists their files under "Data and sources".
- `TRACKER_URL` in `economy/topics.py` is the one place the generators read the tracker's address from.

### BoE SVAR: the unemployment test uses the published model

- **`/svar/validation` and `/svar/methodology`:** the unemployment forecast's backtest now takes GDP from the published model, not from a version without Covid dummies (boe-var-model #69). On all targets its error is 0.95, 1.04, 1.21 and 1.22 times a no-change forecast's at one to four quarters, from 1.06, 1.33, 1.69 and 1.85. Its bands cover slightly less.
- `boe_var` pinned to `8c509a3`. The code the hosted tools run is unchanged apart from an option that is off. No forecast, check or verdict changes.

### Forecasts: a new unemployment round

- **Round `2026-12-29`:** UK unemployment, 2026Q4 to 2027Q3, from the GDP paths of the 28 December round. It replaces the July round in the charts on `/forecasts` and `/economy/topics/jobs`. The July round stays archived and scored.
- Its bands include the unemployment equation's own uncertainty, which July's left out. They still run narrow from two quarters ahead, and the pages say so.
- `forecasts/make_unemployment_round.py` writes the round and refuses to overwrite one.

### BoE SVAR: two forecast options tested together

- **`/svar/validation#flat-path`** compares the published forecast with flat sterling and oil, the 2% inflation anchor, and both (boe-var-model #68). Both together lower the average error by about 7%, or 4% without sterling and oil, but miss a rule set beforehand: the UK CPI score two quarters ahead is 2.1% worse, against a limit of 2%. The published forecast is unchanged.
- The section now uses the 2026Q3 data, like the rest of the page. It still showed the 50 forecast dates of an earlier commit.
- **`/forecasts`** reads the unemployment bands' past coverage from the same stored results as `/svar/validation`. The two pages disagreed (22–48% against 19–46% for the 68% band).

### OBR emulator: an opt-in response to income losses

- **`obr_shock`** takes `income_loss_response` (`--income-loss-response`), off by default, for a household income shock. Where income falls, spending falls by 64p for each pound lost, a Bank of England survey average. A tax rise then costs 0.47 of GDP per pound in the first year, against 0.11 by default and the OBR's 0.33. The result says it is a judgement overlay.
- **`/obr/validation`** shows the three side by side under the income tax limit.
- No default, figure, check or verdict changes. `obr-macro-model` pinned to `a96b476` (obr-macroeconomic-model #112).

### BoE SVAR: one set of forecast bands everywhere

- **`/svar`, `/economy/topics/growth` and `/economy/topics/inflation`** now draw the re-calibrated bands that the home page and `/forecasts` already used. The same forecast was shown with two different ranges. Medians and archived rounds are unchanged. The unemployment satellite's bands stay raw and are labelled so.
- **`forecast_uk`** returns `calibrated_bands` beside the model's own bands, with the same factors, and `pe-macro forecast` prints them. No existing key changes.
- The coverage check on `/evaluation` scores the model's own bands and still fails.

### BoE SVAR: three checks lose their verdict

- **`/evaluation`** goes from 14 passes, 7 fails and 4 without a verdict to 13, 5 and 7. One BoE SVAR row that passed and two that failed no longer get a verdict. No model, value or benchmark changed, so the lower number of fails is not an improvement.
- **Forecast skill:** a forecast with no error at all would pass 13 of the 64 tests, and the rule needs 32. The row still shows 0 of 64, and the site still says the model has no demonstrated forecast skill.
- **UK shocks' share of UK GDP and CPI:** the legend of the paper's Figure 4, which draws these shares, mislabels at least one shock (boe-var-model #67). The dated reasons are in `evaluation/README.md`.
- **`/svar/validation`** no longer calls the monetary policy share "the clearest open gap": the 19% in the figure is most likely UK supply, where this model has 19.6%. The headline gap in the global GDP share now reads 5pp, not 6pp (34.8% against 40%).

### OBR emulator: the OBR's published effect comes first

- **`obr_shock` and `score_reform` (OBR)** return `obr_published`, the OBR's own November 2023 multiplier times the shock, before the model's figures. The CLI and `/obr` lead with it. It matches the OBR by construction and is not a validation.
- **`obr_row`** (`tax` or `welfare`) says what a household costing is. `score_reform` works it out from the reform's parameters. It gives no figure, with the reason, when a reform mixes taxes and benefits or when it is not clear which row fits.
- No model figure, default, check or verdict changes: the two multiplier checks still fail.
- `obr-macro-model` pinned to `4ad63cf` (obr-macroeconomic-model #111).

### BoE SVAR: a second CPI line with a 2% anchor, and FRB/US against history

- **`/forecasts`:** the CPI chart gains a dotted line, the shown round's own simulated paths reweighted so that inflation averages 2% three years out. It is labelled as an assumption. The published forecast, its bands and every archived round are unchanged. `forecasts/make_anchored_line.py` first reproduces the archived medians exactly.
- **`/frb-us/validation`** reports how the Fed's equations track US history from 198 past quarters (us-frb-model #39): better than a simple rule on the 10-year yield, no clear difference on core inflation, unemployment or GDP growth. It is a report, with no verdict on `/evaluation`.

### US HANK: two checks settled by the authors' code

- **`/evaluation`** goes from 12 passes, 7 fails and 6 without a verdict to 14, 7 and 4. US HANK's impact consumption response (0.864% of output against 0.86) and its disutility of labour (1.7135 against 1.713) can now get a verdict, and both pass. We knew both values when we made the change.
- **One benchmark changes:** the disutility of labour is compared with the value the authors' code prints, 1.713, not the 2.073 in the paper's table, which uses an older definition. The dated reason is in `evaluation/README.md`.
- This shows the paper is reproduced, not that its sizes are right for the US. No model result, default or tolerance changes.
- `us-hank` pinned to `6447d3b` (us-hank-model #27, #28 and #29). The first two add options that are off by default and that the hosted tools do not offer.

### DEFINE-UK is off the platform, for now

- **Removed:** the DEFINE-UK pages, its paper and replication report pages, its row on every list and comparison, and the MCP tools `define_list_scenarios`, `define_scenario` and `define_scenario_incidence`. The hosted server goes from 28 tools to 25. The CLI commands `define-scenarios`, `define-scenario` and `define-incidence`, the `EconomicAssumptions.from_define_scenario` constructor and the question type `climate_policy_scenario` go too. This breaks any client that used them.
- **`/evaluation`** goes from 13 passes, 10 fails and 6 without a verdict to 12, 7 and 6. DEFINE-UK's four checks (1 pass, 3 fail) left with the model. No check changed, so the lower number of fails is not an improvement.
- **Old links** redirect to `/models` or to the note on `/evaluation`. The redirects are temporary, so the pages can come back at the same addresses.
- No other model's result, check, rule, benchmark or default changes. The model's own repository is untouched. The LaTeX sources of its paper stay in `papers/define-uk/`, and no page links to them.

### Implementation fidelity: BoE SVAR and US HANK are now "moderate"

- **Both were "strong"**, the grade FRB/US holds for matching the Board's own program (#227). The BoE SVAR misses two of the paper's four variance shares. For US HANK the size of the responses is not established, because the paper does not state its units.
- FRB/US keeps "strong". No model result or evaluation verdict changes.

### Forecast round of 28 December 2026

- **A new BoE SVAR round**, `forecasts/rounds/2026-12-28`, from the hosted model on data through 2026Q3. It covers 2026Q4 to 2029Q4 and is the first drawn with the band factors measured on that data. The home, `/svar`, `/forecasts` and topic charts now show it. Earlier rounds are unchanged.

### BoE SVAR: data through 2026Q3

- **The model** (boe-var-model #65) now uses data through 2026Q3 and is estimated through 2025Q3, two quarters more than before. No check changes its verdict: 51 forecast origins in place of 50, global shocks' share of GDP variance 34.8% (was 34.1%), of CPI variance 49.5% (was 51.3%).
- **The hosted forecast** starts in 2026Q4: GDP growth 2.08%, CPI inflation 3.77% (665 of 10,000 draws accepted, ESS 258.7). `latest_shocks` now reads 2026Q3.
- **No archived round changes.** The round of 26 December keeps the band factors of the model that made it.
- `/svar` said its chart was the 12 November round. It was the 26 December round.

### OBR model: jobs fixed, and an optional Bank of England response

- **The jobs option** (off by default) used 20% of GDP for government output; ONS data say 12% (obr-macroeconomic-model #108). Extra spending of 1% of GDP now raises market sector jobs by 34,000, 52,000 and 61,000 after one, two and three years. Before, they fell.
- **`policy_response`** (new, off by default, obr-macroeconomic-model #107) adds the GDP, inflation and Bank Rate effects once the Bank responds to a demand shock. It is not in the hosted tools.
- Default results and verdicts do not change. Two stored source files change: `demand_overlays.json` and `evaluation_variants.json`.

### Five more checks pass, after changes made with the results known

- **OBR, imports respond by default** (obr-macroeconomic-model #106). The 12-quarter spending multiplier goes from 1.03 to 0.91, inside Ramey's 0.6 to 1. Most of the import response rests on an elasticity of 1 that we assume. The first-year income tax multiplier gets worse, 0.16 to 0.11 against the OBR's 0.3.
- **OBR, the small model answers Bank Rate** for rises of up to four quarters. Inflation falls 0.30 points, inside the Bank of England's 1999 range. GDP falls 0.98%, about three times the range's largest figure; before, 0.06% was too small. That check failed before and fails now.
- **FRB/US, the tightening rows start in 2020Q1**, like the Board's run (us-frb-model #38, macro #335). All three pass. From 2026Q3 unemployment would still fail.
- **`obr_shock`** returns a `small_model` block for Bank Rate and says whether imports responded. Leave out `periods` and Bank Rate runs for 4 quarters, everything else for 12.
- No benchmark or tolerance changed. In total 13 checks pass and 10 fail; before, 8 passed and 12 failed.

### A new look on every page

- **`theme.css`** loads last on all 100 pages: one flat teal band for the header and title, a white page, larger headings and no boxes inside boxes. DESIGN.md §0 describes it.
- **Check squares** show each model's held-out checks on the home page, in its title band and on `/evaluation`: filled passes, hollow fails, dotted has no verdict. They are generated from the evaluation registry.
- **Less text on show.** The home page has one model board instead of cards plus a trust list. `/evaluation` shows about 1,400 words instead of 4,560; each model's table opens on click, and links into a row open it.
- No number, rule or verdict changes. Every model keeps its limit in view.

### Two accuracy options, shown but not used

- **`/svar/validation#flat-path`**: holding sterling and oil at their latest values cuts the BoE SVAR's average error from 1.00 to 0.94 of a random walk with drift (boe-var-model #63, #64). None of the 64 forecasts beats it significantly.
- **`/obr/validation#small-model`**: the OBR's small model gives Bank Rate a path to inflation (obr-macroeconomic-model #105).
- Both were off by default and not in the hosted tools when this was written. The small model is now on; see above.

### A December forecast from the corrected model

- **Round 2026-12-26** is archived and drawn on the home page, `/svar` and the growth and inflation topics. It is the first made with the corrected prior (boe-var-model `af2e5f7`, 580 of 10,000 draws accepted, ESS 227.6).
- **Same data as November.** It starts from 2026Q2, like round 2026-11-12, so it was archived with `--allow-same-edge`. GDP and CPI for 2026Q3 were already published, so its 2026Q3 figures are never scored. The scoreboard still has 10 scored forecasts.

### BoE SVAR: the frozen 2024Q2 forecast owed its CPI fit to a prior error

- **`/svar/validation` and the paper** now give the corrected error beside the published one. With only the prior corrected, the CPI root-mean-squared error goes from 0.32pp to 0.76pp (averages over 20 seeds, July 2026 data) and GDP from 0.31pp to 0.32pp. All 14 outturns stay inside the 68% band. The chart and the paper's table still show the published run, and say so.
- **Evidence:** `papers/boe-svar/figures/edge_prior_check.{py,json}`, tied to the text by a test.

### BoE SVAR paper: updated to the corrected prior

- **Every headline figure** in the paper moves from the run of 24 December to that of 25 December 2026 (boe-var-model `f7c4339` → `af2e5f7`), the commit the site already uses. The global share of UK GDP variance goes from 37.7% to 34.1% and of UK CPI from 52.2% to 51.3%. The paper now lists the GDP share as a gap.
- **Figures 1–3** are redrawn; they dated from August. The 2024Q2 forecast stays as published.
- **The prior's formula** in the paper had the same error as the code and is corrected.

### Page descriptions fit a search result

- Every page's search description is now 160 characters or less; 77 were longer. A test keeps it so. Three US and UK topic summaries and the evaluation and comparison summaries are shorter in link previews too. No figure changed.
- Dates in running text on the DEFINE-UK and US HANK pages are written as "4 Aug 2026".

### Tests see the models and the deployment they are about

- **Validation after a deploy** checks out the commit that was deployed, not the newest main. A model repository's merge redeploys the old main, and on 25 Dec 2026 that run was compared with pins merged a minute earlier and failed.
- **Pull request tests** install FRB/US as well as the OBR emulator and the BoE SVAR. A pull request that changes `integration/pyproject.toml` also runs the whole suite with the slow tests.
- **`/models/compare`** links its FRB/US and OBR sources at the pinned commits. A test rejects links to `main` in a pinned repository.

### Evaluation: five checks that had been left out

- **`/evaluation`** goes from 7 passes and 10 fails to 8 and 12. New: UK shocks' share of UK GDP (passes) and UK CPI (fails) in the BoE SVAR, and DEFINE-UK's 2024 emissions against the official outturn (fails). The FRB/US transfers multiplier and US HANK's disutility of labour are shown without a verdict, with the reason. All five values were known when the rows were written (`evaluation/README.md`).
- **DEFINE-UK 2024 emissions** are compared with the final official figure, 373 MtCO2e, not the provisional 371.
- **Pins.** BoE SVAR, FRB/US and US HANK move to the commits that carry the new rows. No model code and no other figure changes.

### OBR emulator: borrowing is returned, with a label

- **Pin.** OBR `d3deaece` → `71597258` (obr-macroeconomic-model #102, #103). Every model figure is identical; the VAT notes now date the OBR's multipliers (0.35 for VAT, July 2015; 0.33 for any tax, November 2023).
- **`obr_shock` and `score_reform(model="obr")`** return the change in public sector net borrowing, its parts and the central and local split, in £m a quarter (positive = more borrowing). Each row carries `borrowing_label`; the `borrowing` block gives the reason, the sign and the basis. Where the model has no route to borrowing the figures are `null`, not zero. That includes every household costing: the costing entered is the first-round effect.
- **No figure is a full costing.** Receipts never respond to the economy in the listing. `/obr/validation#borrowing` explains the labels.

### BoE SVAR: the prior's lag decay corrected

- **Pin.** BoE SVAR `f7c43397` → `1d854357` (boe-var-model #58). Our prior's standard deviation fell with the square of the lag. In Giannone, Lenza and Primiceri (2015) the variance does (ECB Working Paper 1494, p. 11), and the Bank's paper says it follows theirs. It was a coding mistake that shrank older quarters too hard. The tightness, 0.2, does not change. This replaces the note of 24 December that described the difference.
- **`/evaluation`.** The global share of UK GDP variance goes from pass to fail: 37.7% → 34.1% against about 40%, with a 5pp rule. No other verdict and no rule changes. The average over 256 seeds is 34.8%.
- **Published run.** 586 accepted draws (was 652), ESS 236.8 (267.8). Global share of UK CPI variance 52.2 → 51.3%. Monetary policy is now the smallest domestic shock to GDP. The paper's median responses are inside our 90% set at 100% of points (92%). The +100bp row on `/models/compare` goes from −1.7 to −1.5% for GDP and from −2.5 to −3.7% for the CPI level. The 68% band for GDP includes zero from two quarters after the shock.
- **What it costs.** The average density score (CRPS) is 2.4% worse, or 0.9% without forecasts made in 2020Q2. Without Covid dummies, GDP forecasts eight quarters ahead have 1.62 times the error of no-change (1.05). Published forecasts carry the dummies.
- **Hosted forecast.** 580 accepted draws (696), ESS 227.6 (264.8). Real GDP growth in 2026Q3 goes 1.584 → 1.638% and CPI inflation 2.911 → 2.951%. Medians move by up to 0.18pp for GDP and 0.33pp for CPI. The canary follows. The shock probabilities for 2026Q2 are re-run: world supply is now negative at 71%.
- **Archived rounds and their fans do not change.** Each round keeps the widening factors of the model that made it (`earlier` in `forecasts/band_calibration.json`). `/forecasts` marks the date of the change.
- **Working paper.** Not updated. Its page, and every link to it on `/svar`, say that it was written before the correction. Its figures are frozen in `papers/boe-svar/frozen/` with their commit, and a test checks the paper against those files.
- **Links into a hidden tab.** A link to something in an unselected tab, such as `/svar#more-draws`, now opens that tab.
- **Run records** name the commit that was run. The hosted figures were run at `3bd8352`, whose model code and data are those of the pin.
- **`tools/svar_numbers.py`** fills the SVAR figures on the pages, in `/models/compare` and in the model registry from the model's results at the pin, and fails when a sentence stops being true.

### FRB/US: Ramey (2019) quoted from its abstract

- **`/frb-us/validation`** quoted "a surprisingly narrow range". The abstract says "a fairly narrow range". No figure changes.

### Evaluation page: which choices are ours

- **`/evaluation`** now says that we set the benchmarks, tolerances and thresholds ourselves on 24 December 2026, with the models' values already known. Each rule that uses our own tolerance or threshold says so. `evaluation/README.md` lists the rows that lost a verdict when the benchmarks were first fixed, and the change to the random-walk rule. No rule, tolerance, role, benchmark or verdict changes.

### FRB/US and US HANK pins move to documentation commits

- **Pins.** FRB/US `fbc39f75` → `cdce9cd5` (us-frb-model #35), US HANK `ad50d136` → `1a8fa1dc` (us-hank-model #25). Neither changes the model code, and no published figure moves. FRB/US adds one results field; US HANK rewords two evaluation notes. Rows on `/models/compare` were run at the earlier commits and keep those labels.
- **FRB/US purchases multipliers** (0.74 and 0.66) are now labelled as per chained dollar of federal purchases. Per GDP-deflator dollar they are 0.77 and 0.68. CBO's ranges are marked as not re-checked: cbo.gov refused the request on 25 December.
- **US HANK grids.** The site credited the paper with all the solver grids. The paper prints the income and asset grids; the 50-point auxiliary grid and the investment adjustment cost come from the authors' toolkit notebook.
- **US HANK cumulative multipliers** are now labelled undiscounted, with the discounted values beside them (−0.015 and −0.009 at persistence 0.8).

### OBR emulator: eight more spending lines reach borrowing

- **Pin.** OBR `c1841ef3` → `d3deaece` (obr-macroeconomic-model #101). A shock to debt interest (`DICGOP`, `DIPCOP`), subsidies (`CGSUBPR`, `LATSUB`, `LASUBP`, `LASUBPR`) or the ended EU payments (`EUVAT`, `GNP4`) now raises public sector net borrowing by the shock. Before, a subsidy residual absorbed it. The baseline and every committed result file are identical, so no published figure moves.
- **`obr_shock`** now passes on the model's `nominal_consistent_note`, which says which borrowing totals rise with a spending shock and what does not respond. It was dropped before, for every spending line. The tool still returns GDP, consumption and investment only, not borrowing, and the note says so.

### The hosted server says which model commits it runs

- **`get_model_status`** reports `installed_commit` for the OBR emulator, BoE SVAR, FRB/US and US HANK: the commit, how it was found, or "unknown". It is read from files on the server and never from the pin. It is the commit that was checked out or downloaded at install, and does not detect files edited afterwards.
- **`validate-deployment.yml`** fails when a commit differs from `integration/pyproject.toml` or cannot be read. A run between the merge of a new pin and the end of the redeploy fails, and says that a redeploy may still be running.
- **Image build.** The deploy fails if a model checkout is not at its pinned commit.

### CI tests the model commits we deploy

- **`test-integration.yml` and `publish-pypi.yml`** installed the OBR emulator and the BoE SVAR from their main branches, not from our pins. They now read the commits from `integration/pyproject.toml` through `integration/drift/pinned_requirements.py`. A missing or malformed pin fails the job. A test fails if any workflow names a model repository.

### BoE SVAR: how the prior differs from the framework it cites

- **`/svar/methodology` and `/svar/validation`** now say that our prior's standard deviation falls with the square of the lag, while in Giannone, Lenza and Primiceri (2015) the variance does (ECB Working Paper 1494, p. 11). Ours tightens faster on older quarters. The Bank's paper says it follows theirs. A choice between the two is being evaluated in boe-var-model #55. No result changes.

### BoE SVAR: world CPI on full quarters, and the variance-share check on the paper's statistic

- **Pin.** BoE SVAR `03980564` → `f7c43397`. World CPI now counts only quarters with all three months of data. US CPI for October 2025 was never published, so that month is interpolated. China leaves the series in 2025Q2, when only April is available.
- **The forecast moves are simulation noise.** The new data give a new set of accepted draws. The hosted 10,000-draw forecast has 696 accepted draws (was 702) and ESS 264.8 (270.5). Real GDP growth in 2026Q3 goes 1.596 → 1.584% and CPI inflation 2.914 → 2.911%; the largest move in a median is 0.13 points. Averaged over 256 seeds, no GDP or CPI median moves by more than 0.01 points; that test used 6,000 draws a run, not the hosted 10,000.
- **Published replication run.** 652 accepted draws (was 731), ESS 267.8 (302.4). Global shocks' share of UK GDP variance 36.8 → 37.7%, of UK CPI 49.9 → 52.2% (paper about 50%); domestic shares 39.6% and 25.1%. The share moves are simulation noise: no share averaged over 256 seeds moves by more than 0.25 points. The fall in accepted draws is partly real: the new rule lowers them by about 9 per 10,000 draws on average (standard error 1.8), and the rest of the fall from 731 comes from this seed. The +100bp row on `/models/compare` goes from −1.8 to −1.7% for GDP and from −2.2 to −2.5% for the CPI level.
- **The model's variance-share check now uses the paper's statistic.** It reads the posterior mean of 40,000 draws: 53.8% for UK CPI over 192 seeds, inside its 30–60% band. The statistic was changed after we had seen the old one, a renormalised sum of medians, exceed the limit. The band did not change.
- **Forecast bands.** Two of the 32 factors that widen the fans fall: CPI 90% at five quarters 2.04 → 1.95 and GDP 90% at seven 1.46 → 1.40. The widened fans are redrawn. No archived round changes.
- **`/evaluation`.** No BoE SVAR verdict changes.
- **Working paper.** Rebuilt on the new run. The comparison table's second column is now the model's own pull-request check (40,000 draws, data to 2023Q2), not a 600-draw run.

### Numbers audit of the working papers

- **All four papers.** Each figure about our own results was traced to a committed file. Stale and contradictory ones are corrected, and figures kept from older runs are dated. New tests (`tests/test_paper_numbers_*.py`) tie the headline figures to the result files. No model result changes.
- **OBR.** The validation section, scorecard, government-consumption and corporation-tax experiments and the income tax ratio move to the October 2026 baseline. The +2pp corporation-tax figures are withdrawn: they came from a run made before a fault in the closure was fixed. The income tax ratio was given as both 0.34 and 0.37 after twelve quarters; it is 0.37 of nominal GDP per pound raised. The conclusion no longer says the tax effects have the size the official conventions imply: per pound raised they are about half the OBR's 0.3 in the first year.
- **BoE SVAR.** The PDF is rebuilt on the run of 24 December 2026: global shocks explain 49.9% of UK CPI variance, and the domestic share, 25.3% against about 40%, is the open gap. The text on the 2021–23 inflation surge now matches its own figure: global shocks are about half of the peak, not nearly all of it. The paper and `/svar/validation` now say that the test suite's UK CPI check, on its own statistic, is above its 30–60% band with enough draws (62.2%).
- **DEFINE-UK and FRB/US.** Headline figures were right. Side statements that contradicted the results or each other are fixed.
- **DEFINE-UK pages.** The site said the whole macro block matched Table 4. Four rows pass their gates (population, labour force, unemployment and growth); imports and exports as shares of GDP, the power rows and emissions diverge. No verdict changes.
- **FRB/US pages.** The year-1 purchases multiplier on the October 2026 data is 0.74 on `/papers/frb-us` and in the `/frb-us/validation` scorecard, not the superseded 0.75.
- **Paper pages.** The BoE and OBR pages say which parts of each PDF come from older runs.

### The OBR spending benchmark is the November 2023 figure

- **Evaluation rules.** `gov_consumption_multiplier_y1` is measured against 0.45 (public services, year 0, "Dynamic scoring of policy measures in OBR forecasts", 9 November 2023), the figure the OBR says it currently uses, instead of 0.6 (July 2015). It was changed after our result, 1.018, was known. The row failed before and fails now, by more. The income tax row keeps 0.3 but now cites the same article. The tolerances and every other row stay the same.
- **OBR.** `d3d5f96a` → `c1841ef3`: the opt-in `published_conventions` run and the spending benchmark use the OBR's November 2023 table. No default result changes.
- **Pages and tools.** `/obr` and its tabs, `/models/compare` and the note that `obr_shock` returns for government consumption quote 0.45 for public services in the first year, not 0.6. On `/obr/validation#why-checks-fail`, letting imports respond closes about a fifth (19%) of the gap, and 6% closes on the listing's own equations. `tests/test_obr_gap_shares.py` works both shares out from copies of the model's result files. The income tax figure stays 0.3, now cited to the same article. Ramey's 0.6 to 1 range stays.
- **OBR working paper.** It gives the 2023 figures, and now explains why GDP falls slightly after a government investment shock: a side effect of holding total investment, not a multiplier. Figures from the paper's earlier run are marked as solver residue.

### The hosted server keeps answering while a model runs

- The hosted server ran each tool on its event loop, so one model run stopped it from reading any other request, and Modal answered those with HTTP 408 after 5 seconds. Models now run in one separate process (`model_process.py`). A first attempt with worker threads was reverted the same day: loading a model's compiled libraries can hold Python's global lock, which stops every thread.
- Models still run one at a time, and a waiting call still counts towards Modal's 150-second limit. If the model process stops, or a call runs for more than 600 seconds, the call returns an error that says so and the process is restarted.
- Tool names, schemas, descriptions and results are unchanged. The local server, the CLI and direct Python calls are unchanged.

### Hosted SVAR runs 10,000 draws, DEFINE multiplier range withdrawn, and why the OBR checks fail

- **SVAR.** BoE SVAR `93d4a93f` → `03980564`: the same draws and weights, about 30 times faster. The default for `forecast_uk`, `latest_shocks` and `svar_inflation_incidence` goes from 2,000 to 10,000 posterior draws (702 accepted, ESS 270.5, against 147 and 54.1). Every path is now drawn for the longest horizon and then cut, so a quarter's figure no longer changes with the number of quarters requested. Together the two changes move the hosted medians by up to 0.15pp for GDP and 0.17pp for CPI; `/svar` shows before and after. The default is set once, in `core._SVAR_DEFAULT_DRAWS`. A cold hosted call has not been timed yet.
- **Drift canary.** The SVAR canary now runs the 10,000-draw default against its own committed run (GDP 1.596, CPI 2.914 for 2026Q3), not against the archived 12 Nov round, which predates two model changes. Its tolerance goes from 0.1 to 0.02.
- **DEFINE-UK.** Read at `93698e48`. The low ends 2.08 and 1.73 of the multiplier ranges are withdrawn, as in the model repository: they held the effect of an unrelated parameter difference at its 2026 level, but it grows. 2.25 (nominal) stays, with the caveat that about 0.17 of it comes from that difference in 2027–2031 alone. The clean-room model's baseline is up to 0.195% from the original run on nominal GDP, 0.068% on real GDP and 0.48% on emissions, with world demand growth fitted to that run; with the manual's printed rate the gaps are 3.396%, 1.315% and 1.19%. Its row now shows no verdict instead of a fail, because the check is internal; milestone 2 is open and not claimed.
- **OBR.** `8c1c149a` → `d3d5f96a`: the diagnosis of the failed checks and a clearer government-investment warning. No result changes. `/obr/validation#why-checks-fail` says which missing channel explains each of the five failed checks, and `/evaluation` links to it. No default changes.
- **Forecast rounds.** New rounds will use 10,000 draws, the hosted default, not 6,000. Archived rounds are unchanged.
- **Hosted image.** mcp, starlette, sse-starlette and uvicorn are pinned to the versions the live image ran with from 14 to 24 December. A rebuild can no longer move them. The drift check and the deployment validation now queue behind each other.
- **Hosted jobs.** The job limit goes from 30 to 60 minutes: a cold HANK incidence run took about 26.
- **Slow tests.** Ten FRB/US tests were skipping in every CI job, the nightly one included, because the check looked for an old kind of install. They now run, and where the models are required a missing one fails instead of skipping. `integration-slow.yml` runs the whole integration suite with the slow tests at the pinned commits, weekly and on demand. Pull requests do not run it unless they change that file.
- **BoE working paper.** The PDF was not rebuilt in this change; its page listed the superseded figures. It has since been rebuilt (see the numbers audit above).

### Re-pin all five models to their 24 Dec commits, and fill the evaluation page

- **Pins.** OBR `05f34fb2` → `8c1c149a`, BoE SVAR `bd77c881` → `93d4a93f`, FRB/US `9d9cb08f` → `fbc39f75`, US HANK `30db9a41` → `ad50d136`, in `integration/pyproject.toml` and `integration/modal_app.py`. DEFINE-UK, which has no package pin, is read at `0ae2cf06`. `evaluation/sources/` holds each model's evaluation file at that commit.
- **BoE SVAR.** The importance weights are corrected upstream. Global shocks' share of UK GDP variance 37.6 → 36.8%, of UK CPI 52.0 → 49.9%, effective sample size 333.3 → 302.4. The `/models/compare` +100bp row now reads the 10,000-draw run, not the fast test fixture: GDP −1.6 → −1.8%, CPI level −2.5 → −2.2%. The overview's 2026Q2 shock probabilities are re-run (world demand 95 → 90%, the rest unchanged after rounding). The default 2,000 draws give an effective sample size of 54; the advice for reaching 100 is now 4,000 draws, because 3,500 gives 97.
- **FRB/US.** The hosted default start is 2026Q3, the first quarter after LONGBASE history (it was 2026Q1). A 100bp rate rise lowers GDP by 0.55% at the trough. The effect of the oil lever depends on the baseline oil price, so on the start date; the tool and the page say so.
- **US HANK.** The default persistence of a monetary shock is 0.61 a quarter, the source paper's value (it was 0.9). Productivity stays 0.9. The size of the monetary response is marked "no verdict". The spending multiplier is quoted for the linear solution (0.175) and the nonlinear one (0.251).
- **OBR.** `obr_shock` passes on the model's `imports_note`.
- **DEFINE-UK.** The rebuilt model's gaps to the published run are 1.232% on nominal GDP, 1.402% on real GDP and 9.23% on emissions (the site said 44%). No multiplier from the rebuilt model is shown. The working paper is rebuilt with the same figures.
- Validation tabs that graded a row differently from the evaluation page now follow it or link to it.

### Chart sources and a stale-data notice

- Every generated model chart, the homepage fan and the SVAR outlook now link their source file, and the model repository's file at the pinned commit where there is one (#291). `SOURCES` in `validation/figures/make_charts.py` writes the lines and the table in its README. `tests/test_chart_sources.py` checks that every file a chart reads is linked under it, and that the linked JSON and CSV files hold the numbers the chart prints.
- `/economy` and the UK topic pages show a notice when an announced ONS release date has passed and the store has no newer snapshot (#292, item 3). It does not cover Bank of England or US series, which have no announced date in the store.

### Evaluation page

- New page at `/evaluation`, in the header between Models and Use. `evaluation/build.py` works out each verdict from `evaluation/registry.json` and the copied files in `evaluation/sources/`, and stops if a file is missing or breaks the contract. `/models` and each validation tab link to it.
- The page says where a model's passes come from, names rows that are off their benchmark even when they have no verdict, and says that the model pages grade more rows on an older scale. The two OBR multiplier labels in `registry.json` say "model's own dynamics"; no rule, role or benchmark changes.
- On a phone the header tabs are words only, so all five fit at 375px.
### The SVAR fan chart is on the same basis as its outturns

- **#208.** The live forecast, the scorecard and the incidence join were already converted from log differences to simple yearly rates. The frozen 2024Q2 fan on `/svar/validation` was not: it drew log differences beside ONS simple rates. It is now converted when drawn. CPI RMSE goes from 0.32pp to 0.31pp and GDP stays at 0.32pp; all 14 outturns stay inside the 68% band. No committed forecast file changes. The paper's own figure and table still use log differences.

### US HANK incidence applies the labour tax that pays for the shock

- **#214.** `hank_shock_incidence` scaled pre-tax earnings and left out the flat labour tax that balances the model's government budget. The model's annual-mean change in that tax is now added to the tax rate on all US wages in the shocked run (the employee Medicare rate, the one uncapped flat rate on wages). For a 1% spending rise (persistence 0.8) year-one pre-tax labour income rises 0.28%, but the tax rises 1.16pp and post-tax labour income falls about 1.5%, so the old overlay had the wrong sign for workers.
- **The US earnings change never reached the microsimulation.** `hank_shock_incidence` and `frbus_shock_incidence` passed it as a `simulation_modifier`, which the UK engine applies and the US engine in `policyengine` 6.11.1 ignores without an error. Both tools reported a zero budget change, no winners and no losers. The US input data is now scaled directly, and an incidence run fails if employment income did not move by the factor. A test runs the real US engine.
- `application.labour_tax_rate_change_pp_not_applied` is replaced by `application.labour_tax_rate_change_pp`. `microsim.budgetary_impact_split_bn` separates the tax's revenue from the automatic stabilizers; the cost of the spending itself is in neither.
- `hank_shock` returns `labour_income_post_tax`. The `one_asset` variant returns no tax path, so no tax is applied there and the caveats say so.

### Evaluation rules

- The three FRB/US rows for a 100bp tightening no longer get a verdict: the Board's run starts in 2020Q1 and ours from today's baseline. The reason is now in the registry, and `evaluation/README.md` lists rule changes.
- `evaluation/registry.json` fixes the checks, roles and pass rules for the evaluation page, and `evaluation/README.md` the file each model repository commits. No page or number changes yet.

### Check input types in household calculations

- Number inputs in `calculate_household` and `household_reform_impact` are checked for type: number text is read as the number, and other text is an error that says where it is.
- A reform value must be finite, and `start_job` refuses a year that isn't one.

### Re-pin OBR, BoE SVAR, FRB/US and US HANK to their 14 Dec mains

- **Pins.** OBR `0e44ec87` → `05f34fb2` (obr-macroeconomic-model #86, #87, #89, #90, #91, #94, #95), BoE SVAR `17f5d824` → `bd77c881` (boe-var-model #36–#40, #42, #44), FRB/US `162cfe6a` → `9d9cb08f` (us-frb-model #28, #30, #31), US HANK `58353e5f` → `30db9a41` (us-hank-model #21, #22). In `integration/pyproject.toml` and `integration/modal_app.py`; `forecasts/nowcast.py` and the nowcast workflow read `BOE_REVISION` from there. After a redeploy the hosted tools run these pins. DEFINE-UK is not pinned here and is unchanged.
- **Numbers that move.**
  - `/obr/methodology`: 81 of the 372 equations are dropped at solve time, not 82, so about 291 are solved (obr `docs/how-it-works.md` at `05f34fb`).
  - `/obr/methodology`, runtime: a raw shock (model build and two twelve-quarter solves) takes 7–8 seconds locally at the new pin (measured 14 Dec 2026), where one solve took 30–40 seconds before obr-macroeconomic-model #87. Hosted timings are not re-measured.
  - `/models/compare`, energy question, OBR row (results file `2026-12-14.1`): peak GDP −0.02 → 0.00. The row reads the model repository's transmission audit, which obr-macroeconomic-model #91 regenerated under the default closure; the −0.02 came from an October 2026 audit under the published closure, whose solves did not converge. The verdict stays "off".
  - `/models/compare`, BoE SVAR +100bp row: the sense check on the production run is quoted as −0.14% on impact and about −0.16% at h = 8 for a one-standard-deviation surprise (it said "a trough of about −0.16%"), with the paper's own median beside it (−0.12% on impact, −0.07% by h = 20; `results/irf_vs_paper.md`, boe-var-model #37).
  - `/svar/validation`: the replication table's impulse-response row adds the numerical comparison with the paper's Figures 2–3 (the paper's median inside this run's 90% set at 93% of 1,008 points; impact responses 0.94 to 1.57 times the paper's for 22 of 23).
- **Re-run at the new pins and unchanged.** Every other quoted figure, measured locally on 14 Dec 2026:
  - OBR: Bank Rate +1pp for 12 quarters −128/−406/−472/−500 (£m); the household lever 0.211 and 0.374 per pound (0.328 real at q12); spending +£1,266m rising to +£1,300m; VAT 0.013/0.026/0.043 and 0.175/0.345/0.638 with pass-through; public investment +3,075/+2,901/+2,903 under the investment closure; the five OBR rows of the compare battery. Every quarter converges. `results/demo_shocks.json` and `results/site_figures.json` at `05f34fb` were regenerated at commit `4f03403` (Actions run 49274726498) and match the 18 Nov files, apart from one consumption figure that moves by £0.001m. The calibration scorecard is unchanged.
  - BoE SVAR: the package source and bundled data are those of `17f5d82` plus two opt-in samplers, and every result file the site reads is byte-identical. `forecast_uk` gives the same medians at both commits (2,000 draws: 147 accepted, ESS 55.3; GDP 1.582, CPI 2.912 for 2026Q3). The band factors, the forecast record, `current_forecast.json` and the data edge the nowcast gate reads (2026Q2) do not move; no data refresh is needed.
  - FRB/US: the package source and data are identical at the two commits. The four compare rows with stored paths were re-run and are identical.
  - US HANK: the monetary canary (−0.132pp, +0.493%, +0.097%), the two compare rows with stored paths and the by-quartile consumption split on `/us-hank/validation` (0.36/0.29/0.27/0.28%) are identical. The model now returns `w`, `N`, `i` and `labour_income_post_tax` itself; the adapter's own `w`, `N` and `i` agree with them, and `labour_income_post_tax` is not surfaced yet.
- **`obr_shock` labels.** The labels forwarded since the adapter change above are now set by the pinned model, checked on real runs: `nominal_consistent_legs` is `["PSCE"]` for `CGSB`, `CGOTR` and `LASBHH`, `["CGGPSPSF", "PSCE"]` for `LAPR` and `["PSNI"]` for `CGIPS` under the default closure; `procurement_residual_warning` is set for `CGWS`; `investment_total_warning` is set for `CGIPS` under the investment closure, where PSNI is held; `la_borrowing_identity` and `la_borrowing_note` are set on every run. A welfare shock of £1,000m a quarter for four quarters raises GDP by £92m to £191m (`CGSB`). No page quotes a welfare figure.
- **Links and provenance.** Every source link into a pinned repository, the pin chips, the chart sources and the compare page's run notes name the new commits. A figure measured at an earlier commit keeps that commit, with a note that it is unchanged.
- **Not changed.** `papers/boe-svar/figures/latest_shocks.json` and the shock probabilities on `/svar` are still the run of 21 Nov 2026 at `17f5d82`. Hosted runtime figures for the OBR emulator ("one to five minutes for a raw shock") predate the solver speed-up. No archived round or data vintage is touched.
- **Drift check.** The seven canaries were run locally at the new pins and every quoted value holds. The hosted check compares the deployed revision with `modal_app.py`, so it fails until the server is redeployed.

### Site quality pass: titles, link previews, contrast, a pinned-commit chip and new checks

No published number changes.

- **Pinned commit on every model page.** The hero strip on the four tabs of the OBR emulator, BoE SVAR, FRB/US and US HANK now carries a chip with the model commit this repository installs, linking the model repository at that commit. `tools/model_hero.py` reads it from the `[models]` extra in `integration/pyproject.toml`, and `tests/test_model_pins.py` fails if a page shows, or links a source file at, any other commit (one deliberate link to the pre-refresh SVAR commit is listed there). The microsimulation, OG-UK and DEFINE-UK are not pinned by commit in that file and get no chip.
- **Page titles.** The UK and US topic pages shared a title in four pairs ("Growth — PolicyEngine Macro" twice, and likewise inflation, jobs and reform). Each now leads with the country, as its heading does: "UK growth", "US growth".
- **Link previews.** The 12 release digests and the release-notes index had no Open Graph tags, so a shared link showed a bare URL. They now carry the same set as the rest of the site.
- **Contrast.** Chart source lines (`.vc-source`) and the "No" pills in the `/models` comparison table used the faint text colour on a grey surface, 4.39:1 against the 4.5:1 small text needs. Both use the muted text colour now (about 7:1). In dark mode the primary buttons ("Run a hosted model", "Run a model") set white text on the dark-mode primary teal, 2.58:1; they now use `--primary-foreground`, the token paired with that teal (about 7.5:1). Light mode is unchanged.
- **Source links.** Two links on `/svar/validation` (the unemployment-satellite validation file and the band decision note) pointed at `main`; they now point at the pinned commit `17f5d82`, where both files are byte-identical to `main` today.
- **`/models/compare`, two corrections from the audit in #293** (results file `2026-11-19.3`; no verdict changes). FRB/US spending row: a 1% rise in federal purchases is 0.045% of GDP, not 0.046% (`egfe` is 4.51% of `xgdp` in 2026Q3 in the October 2026 LONGBASE at `162cfe6`), so the impact ratio the page derives from it is 0.83, not 0.81; the stored GDP path is untouched. BoE SVAR row: the response no longer "builds" to h = 8. It is there on impact and roughly flat to h = 8 (−0.39% per 25bp on impact and −0.42% at h = 8 in the audit's 6,000-draw run at the pin). The row's medians still come from the 600-draw fixture.
- **Checks.** `tests/test_site_integrity.py` gains six structural tests: unique page titles, link-preview metadata, unique ids within a page, labelled form controls, header cells on every table, and `rel="noopener"` on new-tab links. `tools/check_external_links.py` checks every external link at a polite rate; it is a manual tool, not a CI gate, because its result depends on other servers.
- **Docs.** `CONTRIBUTING.md` and `tests/README.md` give the current page count (71) and describe the new script, test file and tool.

### Adapters: labels from two open model PRs, `horizon` deprecated

- **`obr_shock`** forwards three more of the model's labels when the model sets them: `subsidy_residual_warning`, `procurement_residual_warning` and `nominal_consistent_legs` (obr-macroeconomic-model #90). The first two say that the listing's subsidy or procurement residual absorbed the shock, so the borrowing figures are not the effect of the spending change. The current pin sets `nominal_consistent_legs` only, for `CGG`; the warnings arrive with a re-pin. It also forwards obr-macroeconomic-model #95's labels saying which borrowing total a shock moved: `la_borrowing_identity`, `la_borrowing_note`, `investment_total_warning`, `procurement_offset_note` and `procurement_offset_m`.
- **`hank_shock` text** now says that at the default persistence of 0.9, above the two-asset sign change at about 0.75, an easing raises the policy rate on impact while the ex-ante real rate falls and output rises. Use about 0.61 for a falling policy rate (us-hank-model #22). The default is unchanged.
- **`define_scenario`** reports a `BaselineParameterMismatch` (define-uk-model #36) as its own refusal, `"refused": "baseline parameter mismatch"`, like the stock-flow one. It fell into the generic branch, whose hint is about a cached run that does not depart from baseline. The class is matched by name, so the adapter works before and after the DEFINE re-pin.
- **`recommend_model`**: `horizon` is deprecated (#210). It never changed the routing. It stays in the tool schema and is echoed back, so no caller breaks; a caller who passes it now gets `horizon_note` (and Python callers a `DeprecationWarning`) saying it was ignored and pointing at each candidate's own `horizon` under `details`.
- **Drift canary `hank_25bp_easing`** gains a `description`: the 25bp is per quarter, a shift in the Taylor-rule intercept of about 100bp annualised. The id is unchanged, so drift reports and #264 still refer to it.

### FRB/US lever units: which add-factors stack, and by how much

- **`rfftay_aerr` does not stack.** The non-inertial Taylor rule has no lag of the funds rate, but the lever carried the inertial rule's text ("periods=4 peaks near +3pp"). Held for four quarters at 1.0 the funds rate is +1.00, +0.82, +0.71, +0.55pp above baseline, never above +1pp. The text now says so.
- **`ebfi_aerr` keeps building.** "1% higher BFI after one period" holds in the shocked quarter only: one 0.01 shock gives +1.0% on impact and +1.79% in the fourth quarter (q4, three quarters after the shock).
- **Per-lever stacking figures.** The six fiscal and demand levers shared one sentence quoting egfe and trp. Each now quotes its own fourth-quarter figure for 0.01 held four quarters: egfe 2.9%, egse 3.7%, trp 2.3pp (was "~2.4pp"), trci 2.95pp, consumption 4.2%, BFI 5.95%. A one-quarter consumption shock is 1.06% on impact and 1.01% in q4. `egfe_aerr` says egfe is about 4.5% of real GDP, so 0.01 is about 0.045% of GDP (was 4.6% and 0.046%). `poil_aerr` says +$10 is about 15% of the baseline price in 2026Q1 and about 10% in the next three quarters.
- All figures are from local solves at us-frb-model `162cfe6` (October 2026 LONGBASE) and match the table in us-frb-model #28. A slow test checks them against the installed model in the nightly contract job. Tool text only; no result changes.

### `hank_shock_incidence`: state the labour-tax financing the overlay leaves out (#214)

- **Gap.** The overlay scales pre-tax employment income by the HANK wage and labor paths and leaves PolicyEngine's taxes unchanged. In the model the labour tax rate moves every period to balance the government budget, and nothing in the result said that leg was missing. At us-hank-model `58353e5`, a spending rise of 1% of GDP (persistence 0.8) gives a pre-tax earnings factor of +0.28% for the first year while the model's labour tax rate is 1.16pp higher on average.
- **Change.** The result now carries a caveat saying the financing is not applied, with the model's annual-mean tax change, and reports it as `application.labour_tax_rate_change_pp_not_applied`. The applied earnings factor and every incidence number are unchanged; applying the tax leg is a separate decision.

### `obr_shock`: household lever no longer fails on a shock shorter than the solve window

- **Bug.** `obr_shock(var="HHDI_ADDFACTOR", ...)` with `periods` below 12 raised `TypeError: float() argument must be a string or a real number, not 'NoneType'` after both solves had run, locally and on the hosted server. The model solves to 2027Q4 at least and leaves the GDP-per-pound ratio undefined in the quarters after the shock ends; the adapter tried to round those. In place since the ratio was added on 16 Nov 2026 (`9b2c8e1d`).
- **Fix.** `gdp_per_revenue_current_price`, `gdp_per_revenue_real` and `cpi_pct_delta` keep `null` for an undefined quarter, so each list still lines up with `results` row for row. No published number changes: the site's figures use 12 shocked quarters, where every ratio is defined.

### Forecast scorecard: score log-basis rounds on the simple four-quarter rate (#208)

- **What was mixed.** The two boe-svar rounds archived in July 2026 hold the model's four-quarter log difference, 100·log(P_t/P_{t-4}). The outturns and the published forecasts beside them are simple rates, 100·(P_t/P_{t-4} − 1). `forecasts/score.py` subtracted one from the other. The adapter has published the simple rate since 6 Nov 2026 (`e2ef6752`), so the 12 Nov round is unaffected.
- **Change.** `score.py` converts a listed log-basis round as it reads it (`LOG_BASIS_ROUNDS`, `100·expm1(x/100)`). The round files are untouched. The map is monotone, so medians and band edges convert exactly and no band result changes. Each affected scorecard entry keeps the archived median as `forecast_archived_log_basis`, and the scoreboard's notes say what was converted.
- **Numbers that move** (`forecasts/scorecard.json`, the `scorecard-*` blocks on `/forecasts`, the record strip on the home page): average miss 0.34 → 0.33pp; average signed error −0.33 → −0.31pp. Per entry, CPI 2026Q2 (round 21 Jul) error −0.12 → −0.09pp; CPI 2026Q3 −0.39 → −0.35pp (21 Jul) and −0.56 → −0.53pp (29 Jul); the four GDP entries move by 0.01pp. Shown medians move with them (CPI 2026Q3, 29 Jul: 2.54% → 2.57%). All nine scored outturns stay inside or outside the same bands.
- **Not changed.** The dated note `notes/2026-07-25-cpi-2026q2` still says the outturn was 0.12pp above the median, which is the log-basis figure it was written with.

### Drift canaries follow the pages; two pinned-model gates

- **HANK canary.** `/connect` quotes `pe-macro hank-shock --kind monetary --size -0.0025 --persistence 0.61` and "about 13bp off the policy rate on impact". The canary ran the tool's default persistence (0.9), a different experiment in which the policy rate rises on impact. It now runs 0.61 and checks the quoted number: policy rate −0.132pp on impact, with output +0.493% on impact and +0.097% at quarter 3 as regression pins (hosted and local agree at us-hank-model `58353e5`).
- **DEFINE canary.** Its quote text said "PASS — peak +0.92% vs ≈+1%"; the page says "PINNED, not a replication — peak +0.92% vs our own 0.7–1.3% band". The text now matches. The check itself is unchanged.
- **Nightly gates** (`tests/test_contract.py`, slow): the household lever must be symmetric and linear to within 2% of its peak response (0.15% at obr-macroeconomic-model `0e44ec8`; 32% and 16% at the non-converging pin in #215), and the hand-typed SVAR data-edge strings must match the last quarter of the pinned data (#225).

### Model pages: provenance review of the SVAR, FRB/US, HANK and DEFINE-UK pages

Every change was checked against the model repository at the pinned commit; no model was run.

- **BoE SVAR** (`boe-var-model` `17f5d82`): the share of draws with a root above 1 is 99.2%, not 99.3% (`covid_volatility_evaluation.json`); Lenza–Primiceri scaling covers 83.6% on the held-out origins the other fixes are scored on (80.7% is all 50 origins); CPI and Bank Rate move by up to 0.03 with the Covid dummies, not "less than 0.02"; UK GDP against drift is p = 0.32–0.42 in the evaluation run and 0.10–0.46 in the published specification; the CI gate is 600 draws with 45 accepted, not "~50-draw"; world trade weights are fixed within three eras, not time-varying; the shock reading says a positive monetary-policy shock is a tightening; the frozen-origin GDP outturns have no recorded vintage, and on the ONS release of 12 Nov 2026 the same medians give an RMSE of 0.24pp.
- **DEFINE-UK** (`define-uk-model` `283f92a`): the clean-room multiplier of 1.52 is set against the upstream's 2.25 (policy window), as the model repository does, not the full-run 2.30; the cumulative figures carry units (£bn) and both windows; the secondary ratio from the policy start (1.75) is given beside the full-run 1.78; define-uk-model #15 merged on 10 Nov, not 6 Nov; the 22 scenario names are 16 distinct solves, two of them refused.
- **FRB/US** (`us-frb-model` `162cfe6`): the transfers row names the matched comparison for each regime instead of "below all three"; source links on the validation page point at the pinned commit, not `main`; the `/models` income-tax row names CBO, the benchmark the validation page uses, not the OBR.
- **US HANK** (`us-hank-model` `58353e5`): the discount-factor variant states its 0.53-a-year discount factor; the methodology gives the Phillips-curve slopes; the spending-multiplier gate is (0, 0.5), as tested; the `/connect` prompt and the US forecasts command state the shock size and persistence.
- **`/models/compare`** (results file `2026-11-19.2`): the SVAR shock is described as a 25bp normalisation (one s.d. is about 10bp), and a stale reference to a 186-draw sense check is gone; HANK quarters use the page's own numbering (impact is q1); the FRB/US spending row says its 0.2 gap to the 2010 FRB-US line is unexplained, where it said the gap was consistent; closed issues are no longer labelled open.
- **Cross-PR consistency** (not at a pinned commit): the capability note and the DEFINE-UK paper source set the clean-room 1.52 against the upstream's 2.25 from the 2027 policy start, as the site does (the committed paper PDF is not rebuilt); the `/models/compare` energy note no longer says the FRB/US tool labels the oil lever "model units" (it says US dollars per barrel); the SVAR gap note replaces "a GDP trough of about −0.16% against the paper's −0.07%" with the paper's response of −0.12% on impact fading to −0.07% by five years against the replication's −0.14%, −0.16% at two years and −0.17% at five. Those figures are from the benchmark in boe-var-model #37 (`results/irf_vs_paper.md`), which is not merged.

### Embedding

- **Any `*.vercel.app` site can embed the Macro site in an iframe.** `frame-ancestors` in `vercel.json` replaces two single `vercel.app` addresses with `https://*.vercel.app`, so decks, dashboards and preview deployments hosted on Vercel can show it live. policyengine.org and localhost stay allowed; the rest of the security policy is unchanged.

### BoE SVAR re-pin to `17f5d82`

- **Pin.** BoE SVAR `c827ab86` → `17f5d824` (boe-var-model #34, world CPI seasonal adjustment; #35, November 2026 MPR comparator and 2026Q3 scoring). After a redeploy the hosted `forecast_uk` and `latest_shocks` run this pin.
- **Replication figures** (`results/summary.md` at `17f5d82`): accepted draws 765 → 731, ESS 368.0 → 333.3; global share of UK GDP variance 38.7 → 37.6%, of UK CPI 41.5 → 52.0% (paper about 50%); domestic share of UK CPI 36.8 → 24.8% (paper about 40%), now the open gap.
- **Evaluation figures** (`rolling_evaluation.json`, `coverage_evaluation.json` at `17f5d82`): smallest adjusted q against drift 0.39 → 0.36; no-change wins after adjustment 3 of 64 → 1 of 64; UK CPI 90% band coverage 78% → 76% at one quarter, 54% → 56% at eight.
- **Shock reading, 2026Q2**: world supply "negative, 70%" → no call (55% positive); 430 of 6,000 draws accepted.
- **Band factors** follow the pin: eight of 32 moved, seven by one step of measured coverage (one origin in 50) and one by two (`forecasts/band_calibration.json`). Archived rounds are untouched.
- **Not changed**: the archived 12 Nov 2026 round shown as the current forecast (it predates #34), the working-paper PDF (the #24 vintage, now labelled) and the compare page.

### OBR page: fiscal rules view and conventions

- **Fiscal rules on `/obr`.** A new "Against the fiscal rules" section sets the October 2026 EFO path for the current budget (Table 6.5) and public sector net financial liabilities (derived from Table 6.14) beside what the model books for the four worked examples (`results/demo_shocks.json` at obr-macroeconomic-model `0e44ec8`). Only the spending example moves the public finances; the section says it is not a rule readout. No existing figure changes.
- **Conventions on `/obr/methodology`.** Step 2 gains a table of the OBR conventions the emulator inherits as EFO Table 1.9 input paths, imposes through an opt-in overlay, or does not reproduce.

### Bank of England gap explanation and one multiplier sign convention (#280)

- **`/models/compare`, 100bp question.** A new unfolded block lists why the two UK rows sit either side of the Bank of England's 1999 range: model, shock, horizon and monetary response, plus what narrows each gap. It is generated from a new optional `gaps` key in `results.json`. No figure in any row changed.
- **Multiplier sign convention.** Every multiplier takes the sign of the OBR's table (EFO July 2015, Box 3.2): GDP gained per unit spent, GDP lost per unit of tax raised, so the usual response is positive. The compare columns, `/obr` and `/obr/validation` now use that one wording ("GDP fall per £", "GDP moved per pound" and "ratio" are gone). No number changed sign: the wording was mixed, the values were already positive.
- **SVAR draws.** The 100bp row's description of the published replication run follows boe-var-model `17f5d82`: 765 accepted draws → 731, effective sample size 368.0 → 333.3 (`results/summary.md`). The row's medians are still the fast fixture's.
- **OBR benchmark source.** The spending and tax benchmarks name EFO July 2015 Box 3.2 as the source of 0.6 and 0.3, and note that the OBR's November 2023 article gives 0.45 for public services and 0.33 for tax (obr-macroeconomic-model `docs/published_model_review.md`, G11).

### Model re-pin and site review (#278, #279)

- **#278: model pins.** OBR `2965e82d` → `0e44ec87` (main after obr-macroeconomic-model #74 and #75), BoE SVAR `c13a9c91` → `c827ab86`, FRB/US `846eeb5c` → `162cfe6a`, US HANK `551a40d3` → `58353e5f`. After a redeploy the hosted tools run these pins. The FRB/US and US HANK compare rows with stored paths re-run identically; the OBR rows were re-run at `0e44ec8`.
- **#278: OBR figures at `0e44ec8`.** Anchored GDP MAPE 0.44% → 0.24% (consumption 0.72% → 0.40%); anchored unemployment now follows the EFO by construction (obr #74, the forecast population on the EFO path). Free-running real GDP error (not OBR forecast error) 4.25% → 4.24% (consumption 7.24 → 7.23, unemployment 1.17pp → 0.62pp, company profits 12.32 → 12.88), 9 of 11 lines in band; on the way, holding household taxes on their data path (obr #71) had moved GDP to 4.05%. Spending multiplier 1.01 → 1.04 by q12 (was 1.05), with borrowing now rising by the cash cost (obr #75); tax ratio at q12 0.38 → 0.37 in current prices. FRB/US against Laforte (2018) moves to the Board's own 2020Q1 design (unemployment +0.228pp against +0.219pp, 1.04×); its size-of-responses verdict is re-banded partial → pass on the model repository's ±10% gate. DEFINE-UK headline multiplier 2.30 → 2.25 (2027 policy start to 2040). US HANK: one published magnitude matched within about 2%.
- **#278: tool output.** `hank_shock` returns `i` (the nominal policy rate the Taylor rule sets) and `high_mpc_share`; `obr_shock` gains `price_passthrough` (default off) and a closure-aware capital-spending caveat. README counts 28 MCP tools.
- **#279: site review.** Accuracy, design and function fixes across every in-scope page at 1440, 820 and 375 wide, light and dark. `frbus_summary` quotes the October-vintage 100bp responses (−0.55% → −0.56%, +0.26pp → +0.28pp); the DEFINE-UK default horizon reads 2027–2040 (was 2023–2037). Home-page result chips use the dot-and-word chip style (no tick or warning icon).

### Site redesign stack (#200)

Bullets by PR, in merge order. Every PR listed here merged with #200 on 10 November 2026.

- **#200: site redesign.** Every page uses the Autumn Budget 2026 layout (header band, title band, sub-tabs, cards with expanders), with `DESIGN.md` as the spec. URLs, numbers and data are unchanged.
- **#204: question router on `/models` and a new `/glossary`.** Model cards filter by question and country; `/connect` gives copy-paste setup and `/contact` lists self-serve routes. No numbers changed.
- **#206: model pages.** One-column methodology, one overview order, and model names instead of ids.
- **#206: FRB/US comparators.** The worked-shock reference moves from the 2014 FEDS Note (gap −0.4pp, core PCE −0.08pp) to Laforte (2018) for the current model (gap −0.486pp, core PCE −0.0345pp, unemployment +0.219pp at q8); multiplier ranges move to CBO's converted ranges (for example Coenen 0.7–1.0 → CBO 0.45–1.82).
- **#205: forecast-evaluation scoreboard.** `/forecasts` leads with the record (band coverage, mean absolute error beside the no-change benchmark, forecasts scored), the archive is flat, and charts carry units and sources. `forecasts/scorecard.json` is unchanged.
- **#219: `/models/compare`.** One table per question (six questions × five models) with the exact call, a sourced benchmark and a verdict. The FRB/US benchmark is Laforte (2018) (band −0.53…−0.40 → −0.486…−0.459).
- **#216: integration-layer scenario sweep fixes.** `score_reform(model="obr")` places PolicyEngine-UK costings on fiscal-year quarters (default window `2026Q1..2030Q4` → `2026Q2..2031Q1`); `svar_forecast` returns simple y/y rates rather than log differences; `frbus_shock` reports rates as level deviations; `hank_shock` returns the `tax` series; invalid inputs (NaN sizes, unknown question types, out-of-window years) are refused before solving.
- **#226: hosted OBR pin** `1ed742c` → `e4d7faa` (obr-macroeconomic-model main). After a redeploy, hosted Bank Rate +100bp ΔGDP q4/q8/q12 moves −446/−525/−490 → −431/−482/−416 £m, matching the site, and the default `score_reform` cumulative ΔGDP for a basic-rate rise moves +£5.6bn → −£18.3bn.
- **#229: weekly drift check.** `integration/drift/canaries.json` compares one cheap hosted call per model with the number the site quotes for it and reports value, provenance and revision mismatches.
- **#231: BoE SVAR replication figures** are labelled with their run vintage (boe-var-model `845e2a4`) and their `results/` links are pinned to it. No number changes.
- **#232: BoE SVAR figures updated to the 2026Q2 data refresh** (boe-var-model #24, `d4ec3e7`): accepted draws 744 → 765, ESS 356.1 → 368.0, global FEVD share of UK GDP 37.4 → 38.7 and of UK CPI 42.3 → 41.5, rolling origins 49 → 50, smallest adjusted q 0.36 → 0.39 (published spec 0.40 → 0.42), fast-config GDP/CPI 42.0/37.6 → 40.1/40.1.

<!-- Site redesign stack (#200) entries go above this line; data pipeline (#221, #228) entries go below it. Keeping them apart lets both stacks merge in either order. -->

### Data pipeline (#221, #228)

- **#221: data pipeline.** A scheduled refresh now runs fetch, ingest, score and the CI gates in one driver (`data/refresh.py`) and updates one checked bot PR; the nowcast exits with an error when its calendar is stale instead of doing nothing.
- **#228: snapshot recovery tool.** `data/recover_orphaned_snapshots.py` recovers the 50 orphaned refresh snapshots with repeat days dropped; the refresh carry step also drops repeated releases. No file under `data/vintages/` is added by this change.

### Hosted tools

- **`hank_shock` and `hank_shock_incidence`: `persistence` is required for `fiscal_spending`.** It used to default to 0.9. The spending multiplier depends on it (impact multiplier 0.175 at 0.8, 0.075 at 0.9), so a call without it now fails with that explanation (decision on us-hank-model #5). Monetary and productivity shocks keep the 0.9 default.

## [0.2.0] — 2026-08-11

Access and verification release. Nothing about any model's behaviour or any
published number changed; this makes the data usable from outside the
repository and makes a class of silent regression fail loudly in CI.

### Added

- **A browsable data store at `/forecasts#data`.** The append-only point-in-time
  archive under `data/vintages/` had no route into it from the site at all. It
  now catalogues all 20 tracked ONS, Bank of England and FRED series with their
  vintages, and carries a runnable "as-of" recipe for reconstructing any series
  exactly as it was published on a given date — the reason the archive exists.
  It sits in the forecast record rather than on a page of its own, because
  reproducing a score against the data as it stood is what the store is for.
  Generated by `data/build_page.py`, which has a `--check` mode gated in CI.
- **A release calendar** at `/data/calendar.ics`, built from the `next_release`
  field already present in each snapshot. Ten ONS releases are announced; Bank
  of England and FRED series do not publish the field, and the page says so
  rather than implying nothing is scheduled.
- **CORS on `/data`.** `Access-Control-Allow-Origin: *` plus explicit methods,
  so browser-side notebooks and dashboards can consume the JSON directly.
  Previously this worked only incidentally, as a Vercel platform default.
- **Cache headers matched to mutability.** Vintage snapshots are immutable by
  construction and are now served `max-age=31536000, immutable`; `latest/`,
  `MANIFEST.json` and the calendar move, and get a short TTL with
  `stale-while-revalidate`.
- **A repo-root test suite** (`tests/`, stdlib-only, needs nothing but pytest):
  internal-link resolution across every HTML page honouring `cleanUrls` and the
  `vercel.json` redirect table, page metadata and canonical-path agreement,
  accessibility checks (alt text, single `h1`, no skipped heading levels,
  anchor targets resolve), sitemap coverage, data-store integrity (schema,
  chronology, `latest/` matching the newest vintage, manifest agreement), and
  repository hygiene.
- **`data-immutability.yml`** — CI enforcement that nothing under
  `data/vintages/` is ever modified or deleted, mirroring the existing
  guarantee for `forecasts/rounds/`. The archive's whole value is that a
  snapshot cannot be silently rewritten; that was previously convention.
- **`site-tests.yml`** — runs the repo-root suite on every pull request.
- **`publish-pypi.yml`** — publishes `policyengine-macro` to PyPI on GitHub
  release via Trusted Publishing (OIDC, no stored token). Lands **dormant**:
  a maintainer must configure the trusted publisher on pypi.org first.
- **Project governance files** — `CONTRIBUTING.md` (the generated-page,
  append-only and capability-registry rules that were previously tribal
  knowledge), `SECURITY.md` (including archive tampering as an explicitly
  in-scope report), `CITATION.cff`, and this changelog.
- **PyPI packaging metadata** in `integration/pyproject.toml` — readme,
  authors, keywords, classifiers and project URLs.

### Changed

- `integration/pyproject.toml` version `0.1.0` → `0.2.0`.
- The UK and US Economy pages link to the data store from their release tables.
- `site-provenance.yml` gains the `data/build_page.py --check` gate.

### Not included

- **A DOI.** `CITATION.cff` is ready for the identifier once the repository is
  connected to Zenodo and a release is minted.
- **A browser reform scorer.** Running any model still requires a terminal —
  the CLI, the MCP server, or the Python API. Putting a scoring form on the
  site needs a REST shim on the Modal app, CORS there, and a CSP change, and is
  tracked separately.

## [0.1.0]

Initial integration layer: the `pe-macro` CLI and the MCP server over the OBR
macroeconometric emulator, the Bank of England structural VAR, FRB/US, US HANK,
OG-UK and the PolicyEngine microsimulation, with the hosted server
auto-deployed to Modal by CI.
