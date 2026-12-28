# Evaluation contract

`registry.json` fixes, for every check: its id, model, section, role, label, pass rule and benchmark. Model repositories supply values, intervals, evidence and notes. Since 24 December 2026 they do not choose what they are measured against. The first benchmark numbers are the ones in the model repositories' own files, committed minutes earlier, where each stood beside the model's value. The exception is the random-walk row's threshold of 32, which we set here. A model repository can still remove its own verdict by marking a benchmark `approx`. `evaluation/build.py`, added with the page, works out the verdicts. It fails on an unknown id, a role that differs from the registry, or a benchmark number that differs from the registry.

Each model repository commits `results/evaluation.json`, written by `scripts/build_evaluation.py`, which has a `--check` mode run in CI:

```json
{"schema": 1, "model_id": "boe-svar", "generator": "scripts/build_evaluation.py", "data_vintage": "...",
 "checks": [{"id": "coverage_90_raw", "role": "held_out", "value": 0.766, "unit": "share", "interval": [0.63, 0.86],
   "benchmark": {"kind": "point|range|nominal|none", "value": 0.90, "low": null, "high": null,
                 "source": "full citation", "locator": "Table 3, p. 6", "url": "https://...",
                 "quote": "at most 15 words from the source showing the number", "opened": "2026-12-24", "approx": false},
   "evidence": {"path": "results/coverage_evaluation.json", "test": "tests/test_x.py::test_y"},
   "note": "what this does not show"}]}
```

## Rules

- Only `held_out` rows can get a verdict: pass or fail.
- No verdict, with the reason shown: the registry gives a `no_verdict_reason`; the value is null; or the model repository marks the benchmark `approx`, meaning that the source could not be opened, the table and page were not found, or the number is not like for like.
- `range`: pass when low <= value <= high.
- `point`: pass when |value - benchmark| <= tolerance x |benchmark| (`relative`) or <= tolerance (`absolute`). Signs must agree.
- `printed_precision`: pass when the value, rounded half away from zero to the decimals of `benchmark.printed`, equals it.
- `coverage`: pass when the nominal level is inside the bootstrap 95% interval, ends included. A wide interval passes easily, so the page shows the interval beside the verdict.
- `at_least`: pass when the value is at or above `benchmark.value`. The registry describes what is counted.
- There is no composite score and no ranking of models.
- A rule or benchmark changes only in its own pull request, with the reason. The rules were set on 24 December 2026, after the values at the time were already known, so they are not pre-registered.

## Changes to the rules

- 24 December 2026, at the first fixing of the benchmarks: five more rows lost a verdict after their values were known. The first rules, set 18 minutes earlier, would have given them one. Three would have passed: the gap to pyfrbus, the basic-rate costing and US HANK's impact consumption. Two would have failed: US HANK's spending multiplier and its MPC. The FRB/US multiplier against CBO's range also got a registry reason for having no verdict. Its value is inside the range, but its repository had already marked that benchmark `approx`, so it never had a verdict.
- 24 December 2026, at the same fixing: the random-walk rule changed from an RMSE ratio below 1 with q below 0.1 to at least 32 of the 64 forecasts with a ratio below 1 and q below 0.05. The row fails on both: no forecast had q below 0.1.
- 24 December 2026: the three FRB/US rows for a 100bp tightening no longer get a verdict. The Board's published run starts in 2020Q1 and ours starts from today's baseline, and the response depends on the start date. The change came after the results were known. From the start date then in use, core PCE and the output gap would have passed and unemployment would have failed, at 1.26 times the Board's figure. Started in 2020Q1, all three would have passed. The page still shows the values and the distances.
- 24 December 2026: the OBR spending benchmark changes from 0.6 (July 2015) to 0.45 (November 2023), the figure the OBR says it currently uses. We changed it after seeing our result, 1.018. The row failed before and fails now, by more. 0.45 is the public services figure for year 0 of the OBR's table; year 1 is 0.42. The article does not define year 0. We match it to our first four quarters because the shock starts in the first of them. The rule, a 10% tolerance, does not change. The income tax benchmark keeps its value, 0.3, but its source moves from July 2015 to the same article, whose text gives 0.3 for income tax. The table's single tax row is 0.33 in year 0; the row fails on both.
- 25 December 2026: five checks added that had been left out. A review the day before had listed results the repositories report but this page did not. All five values were known when the rows were written, and each rule copies the one already used for the nearest row.
  - BoE SVAR, UK shocks' share of UK GDP (41.8%, passes) and of UK CPI (26.4%, fails) against about 40%, within 5 points. They come from the same paragraph as the global shares and are not independent of them.
  - DEFINE-UK, 2024 emissions against the official outturn (401.5 against 373 MtCO2e, 7.6% above, fails), within 5%. The benchmark is the final figure of 5 February 2026. The provisional 371 would fail too.
  - FRB/US, transfers multiplier (0.28 against 0.36 to 1.52). It is below the range but has no verdict: the range is our derivation and the CBO report could not be opened.
  - US HANK, disutility of labour (1.7135 against a printed 2.073). It has no verdict: the two agree only after converting between two definitions, a step found after the mismatch.
- 26 December 2026: the three FRB/US rows for a 100bp tightening can get a verdict again. They lost it on 24 December because our run started from today's baseline and the Board's from 2020Q1. The FRB/US repository now scores a run that starts in 2020Q1, like the Board's. The benchmarks and the 10% tolerance do not change. We knew the result when we made this change: the entry of 24 December already says that all three pass from 2020Q1. They are 0.96, 0.97 and 1.04 times the Board's figures for core PCE, the output gap and unemployment. Started from today's baseline, unemployment would still fail. These rows check that the solver reproduces the Board's model. They do not show that the model describes the economy.
- 26 December 2026, no rule changed but five verdicts did: the OBR model's defaults changed after their effect on these rows was known. Imports now respond to demand, and the OBR's small model answers Bank Rate. Two rows went from fail to pass (the 12-quarter spending multiplier, and inflation after a Bank Rate rise). Two that fail got further from their benchmarks (the income tax multiplier, and GDP after a Bank Rate rise). The other three verdicts are the FRB/US rows in the entry above.
- 28 December 2026, no rule, benchmark or verdict changed: DEFINE-UK's four checks (1 pass, 3 fail) left the page. The model was taken off the platform for now. No check changed. We knew all four values when we removed them, and three of them fail. The page therefore goes from 13 passes, 10 fails and 6 without a verdict to 12, 7 and 6. The lower number of fails is not an improvement in any model. The checks removed are the 2025, 2030 and 2040 baseline emissions against the authors' manual (passes, fails, fails) and the 2024 emissions against the official outturn (fails). DEFINE-UK's six rows that never had a verdict left with them. Older entries above still describe them.
- 28 December 2026: two US HANK rows can get a verdict, and one benchmark changes. We knew both of our values when we made this change, and both rows go from no verdict to pass. We opened the paper's replication file on the publisher's site and read the authors' code; we did not run it.
  - Impact consumption after the paper's monetary shock (0.864 against 0.86). It had no verdict because the figure does not state its units, and ours were inferred from the match. The authors' code settles them: it plots 100 times the change in consumption, with steady-state output equal to 1, so the figure is a percentage of output. The benchmark and the 10% tolerance do not change.
  - Disutility of labour. The benchmark changes from 2.073, the paper's table, to 1.713, the value the authors' code prints for the same table. Ours is 1.7135. The table uses an older definition, 1.21 times larger. Against the table's 2.073 the row would still not match without that conversion. The rule, equal at the printed precision, does not change.
  - Both show that the paper is reproduced. Neither shows that the model's sizes are right for the US. The spending multiplier and the MPC, which bear on that, still have no verdict.
