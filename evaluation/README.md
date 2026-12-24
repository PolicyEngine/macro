# Evaluation contract

`registry.json` fixes, for every check: its id, model, section, role, label and pass rule. Model repositories supply values and benchmarks only. `evaluation/build.py` works out the verdicts and fails on an unknown id or a role that differs from the registry.

Each model repository commits `results/evaluation.json` (DEFINE-UK: `validation/evaluation.json`), written by `scripts/build_evaluation.py`, which has a `--check` mode run in CI:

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

- Only `held_out` rows get a verdict: pass, fail or no verdict.
- `range`: pass when the value is inside the range. `point`: pass within the registry's tolerance. `printed_precision`: pass when the value rounds to the printed number.
- `skill`: pass when the ratio to a random walk with drift is below 1 and the Benjamini-Hochberg q value is below 0.10. `coverage`: pass when the nominal level is inside the bootstrap 95% interval.
- A benchmark whose source could not be opened, or whose table and page could not be found, has `approx: true` and gets no verdict.
- Rows that cannot be computed stay in the file with `value: null` and the reason in `note`.
- There is no composite score and no ranking of models.
- A rule changes only in its own pull request, with the reason. The rules were set on 24 December 2026, after most values were already known, so they are not pre-registered.
