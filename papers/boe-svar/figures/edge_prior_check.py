"""What the 2024Q2-edge forecast owes to the prior error corrected in December 2026.

Table 2 of the paper scores a run of 17 July 2026. That run used a prior that
shrank distant lags too hard (boe-var-model issue #57). This script repeats the
run with the old and the corrected prior on two datasets, the one the run used
and the current one, over several seeds. Only the prior differs along a row.

It reads the model code and data from git revisions of the checkout, so the
result does not depend on the checkout's state. It writes edge_prior_check.json.
The figure run itself stays frozen; see make_figures.py.

Usage: BOE_VAR_MODEL=~/boe-var-model python edge_prior_check.py [--seeds N]
"""

from __future__ import annotations

import argparse
import io
import json
import math
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = Path(os.environ.get("BOE_VAR_MODEL", Path.home() / "boe-var-model")).expanduser()

PRIORS = {
    "old": "f7c43397ccfc86d6fb4c4f0255bcfa9405d84781",
    "corrected": "af2e5f7",
}
DATASETS = {"july_2026": "b14a8e9", "december_2026": "af2e5f7"}
FIRST_SEED = 20250718  # the forecast seed of make_figures.py
N_DRAWS = 3000
QUARTERS = ["2024Q3", "2024Q4", "2025Q1", "2025Q2", "2025Q3", "2025Q4", "2026Q1"]
OUTTURNS = {  # as in make_figures.py
    "gdp": [1.0, 1.5, 1.3, 1.4, 1.3, 1.0, 0.9],
    "cpi": [2.0, 2.5, 2.8, 3.5, 3.8, 3.4, 3.1],
}
COLUMNS = {"gdp": 7, "cpi": 5}


def git(*args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(REPO), *args])


def one_cell(source: str, csv: str, seeds: int) -> dict:
    """Runs in its own process: ``source`` decides which model code is loaded."""
    sys.path.insert(0, source)
    import numpy as np
    import pandas as pd
    from boe_var import forecast
    from boe_var.bvar import BVAR
    from boe_var.data import load_data
    from boe_var.identification import identify

    df = load_data(csv).loc["1992Q1":"2024Q2"]
    est = df.loc[:"2023Q2"]
    covid = pd.period_range("2020Q1", "2021Q2", freq="Q")
    dummies = np.column_stack([(est.index == q).astype(float) for q in covid])
    y = df.to_numpy(float)
    runs = []
    for seed in range(FIRST_SEED, FIRST_SEED + seeds):
        rng = np.random.default_rng(seed)
        draws = BVAR(est.to_numpy(float), lags=4, dummies=dummies, lam=0.2, mu=1.0)
        accepted = identify(
            draws.sample_posterior(N_DRAWS, seed=seed), rng=rng, compute_weights=False
        )
        bands = forecast.forecast_bands(
            [(d, b) for d, b, _ in accepted], y, horizons=len(QUARTERS), n_paths=5, rng=rng
        )
        yoy = {k: forecast.yoy(np.vstack([y[-4:], v])) for k, v in bands.items()}
        run = {"accepted": len(accepted)}
        for name, i in COLUMNS.items():
            simple = {k: [100 * (math.exp(x / 100) - 1) for x in v[:, i]] for k, v in yoy.items()}
            out = OUTTURNS[name]
            run[name] = {
                "medians": simple["median"],
                "rmse": math.sqrt(sum((m - o) ** 2 for m, o in zip(simple["median"], out)) / len(out)),
                "inside_68": sum(a <= o <= b for a, o, b in zip(simple["lo68"], out, simple["hi68"])),
            }
        runs.append(run)

    def average(pick) -> float:
        return round(sum(pick(r) for r in runs) / len(runs), 3)

    cell = {"accepted": average(lambda r: r["accepted"])}
    for name in COLUMNS:
        errors = [r[name]["rmse"] for r in runs]
        cell[name] = {
            "rmse": average(lambda r: r[name]["rmse"]),
            "rmse_lowest": round(min(errors), 3),
            "rmse_highest": round(max(errors), 3),
            "inside_68": average(lambda r: r[name]["inside_68"]),
            "medians": [average(lambda r: r[name]["medians"][q]) for q in range(len(QUARTERS))],
        }
    return cell


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seeds", type=int, default=20)
    ap.add_argument("--cell", nargs=2, help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.cell:
        print(json.dumps(one_cell(*args.cell, args.seeds)))
        return
    with tempfile.TemporaryDirectory() as tmp:
        jobs = {}
        for prior, revision in PRIORS.items():
            code = Path(tmp) / prior
            tarfile.open(fileobj=io.BytesIO(git("archive", revision, "src"))).extractall(code, filter="data")
            for data, data_revision in DATASETS.items():
                csv = Path(tmp) / f"{data}.csv"
                csv.write_bytes(git("show", f"{data_revision}:data/boe_var_data.csv"))
                jobs[prior, data] = subprocess.Popen(
                    [sys.executable, __file__, "--seeds", str(args.seeds), "--cell", str(code / "src"), str(csv)],
                    stdout=subprocess.PIPE, env={**os.environ, "OMP_NUM_THREADS": "2"},
                )
        cells = {key: json.loads(job.communicate()[0]) for key, job in jobs.items()}
    out = {
        "about": "Averages over seeds of the 2024Q2-edge forecast, by prior and dataset. Simple yearly rates, per cent; errors in percentage points.",
        "seeds": args.seeds,
        "first_seed": FIRST_SEED,
        "draws_per_seed": N_DRAWS,
        "quarters": QUARTERS,
        "prior_code_revision": PRIORS,
        "data_revision": DATASETS,
        "results": {d: {p: cells[p, d] for p in PRIORS} for d in DATASETS},
    }
    (HERE / "edge_prior_check.json").write_text(json.dumps(out, indent=1) + "\n")
    for d in DATASETS:
        for p in PRIORS:
            c = cells[p, d]
            print(d, p, c["accepted"], {k: {a: b for a, b in c[k].items()} for k in COLUMNS})


if __name__ == "__main__":
    main()
