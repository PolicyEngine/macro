#!/usr/bin/env python3
"""Archive an unemployment forecast made from the newest boe-svar round.

    python3 forecasts/make_unemployment_round.py --round YYYY-MM-DD
    python3 forecasts/make_unemployment_round.py --check   # recompute the newest, write nothing

Unemployment is not in the VAR. A separate equation turns the VAR's GDP growth
into the ONS unemployment rate. This draws the same simulated GDP paths as the
newest archived round (the hosted forecast uses fixed seeds), checks that their
medians are that round's to the last stored digit, and only then applies the
equation, with its own residual and coefficient draws. The central path is the
equation applied to the GDP median, which is what the backtest scores.

Four quarters only, the range that was tested. Refuses to overwrite a round.
Needs boe_var and integration/src on the path; CI does not run it, and
forecasts/tests/test_unemployment_round.py checks the stored file instead.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "integration" / "src"))
HORIZONS = 4
SEED = (1, 1)


def build(source: Path) -> dict:
    import numpy as np
    from boe_var import analysis, forecast, unemployment_satellite as satellite
    from policyengine_macro import core

    archived = json.loads(source.read_text())
    est = core._estimate(archived["model"]["draws"])
    y = est["y_full"]
    gdp = list(est["df_full"].columns).index(core._COL_GDP)
    # Same seed, order and horizon as core.svar_forecast.
    rng = np.random.default_rng(1)
    rates, weights = [], []
    for i, (draw, _) in enumerate(est["pairs"]):
        for _ in range(5):
            path = forecast.sample_forecast(
                draw, y, horizons=core._SVAR_MAX_HORIZONS, rng=rng)
            rates.append(forecast.yoy(np.vstack([y[-4:], path])))
            weights.append(est["weights"][i])
    rates, weights = np.asarray(rates), np.asarray(weights)
    median = analysis.aggregate(list(rates), weights=weights)["median"][:, gdp]
    again = forecast.log_to_simple_pct(median)
    gaps = [abs(again[h] - row["gdp"]["median"])
            for h, (_, row) in enumerate(sorted(archived["forecast"].items()))]
    if max(gaps) > 0.0011:
        raise SystemExit(f"the archived GDP medians were not reproduced: largest gap {max(gaps):.4f}pp")

    index = est["df_full"].index
    fit = satellite.fit_default([str(q) for q in index[4:]], forecast.yoy(y)[:, gdp])
    quarters, u = satellite.load_unemployment()
    if quarters[-1] != str(index[-1]):
        raise SystemExit(f"unemployment ends in {quarters[-1]}, GDP in {index[-1]}")
    last, change = float(u[-1]), float(u[-1] - u[-2])
    centre = fit.forecast(median[:HORIZONS], last, change)
    bands = satellite.unemployment_predictive_bands(
        fit, rates[:, :HORIZONS, gdp], last, change,
        np.random.default_rng(SEED), weights=weights)
    start, end = satellite.DEFAULT_SAMPLE
    return {
        "schema_version": 1,
        "model": {
            "name": "okun-unemployment",
            "description": "An equation that turns the boe-svar GDP growth forecast into the ONS "
                           f"unemployment rate (MGSX), fitted by OLS on {start}-{end} without the "
                           f"Covid quarters: alpha={fit.alpha:.4f}, beta={fit.beta:.4f}, "
                           f"gamma={fit.gamma:.4f}, sigma={fit.sigma:.3f}pp, n={fit.nobs}, R2={fit.r2:.3f}.",
            "source_pipeline": "forecasts/make_unemployment_round.py, boe_var.unemployment_satellite at "
                               + archived["provenance"]["source_revision"],
            "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
            "seed": list(SEED),
        },
        "information_set": {
            "data_edge": str(index[-1]),
            "forecast_start": str(index[-1] + 1),
            "first_period": str(index[-1] + 1),
            "last_period": str(index[-1] + HORIZONS),
            "gdp_input": f"archived round {source.relative_to(ROOT)}",
            "gdp_input_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "unemployment_input": f"ONS MGSX through {quarters[-1]} (u={last:.1f}, du={change:+.1f})",
        },
        "units": "percent, unemployment rate level",
        "variables": ["unemployment"],
        "bands": "joint",
        "caveats": [
            "Four quarters only, the range that was tested. The central forecast does not beat "
            "no-change significantly at any of them.",
            "Bands carry GDP, residual and coefficient uncertainty. They still run narrow from two "
            "quarters ahead: see band_coverage in boe-var-model "
            "results/unemployment_satellite_validation.json.",
        ],
        "benchmarks": {"random_walk": None, "drift": None, "ar1": None, "official": None},
        "forecast": {str(index[-1] + h + 1): {"unemployment": {
            "median": round(float(centre[h]), 4),
            **{k: round(float(bands[k][h]), 4) for k in ("lo68", "hi68", "lo90", "hi90")},
        }} for h in range(HORIZONS)},
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    what = ap.add_mutually_exclusive_group(required=True)
    what.add_argument("--round", help="the new round's date")
    what.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if args.check:
        path = sorted((HERE / "rounds").glob("20*/okun-unemployment.json"))[-1]
        stored = json.loads(path.read_text())
        source = ROOT / stored["information_set"]["gdp_input"].removeprefix("archived round ")
        same = build(source)["forecast"] == stored["forecast"]
        print(("reproduced: " if same else "NOT reproduced: ") + str(path.relative_to(ROOT)))
        return 0 if same else 1
    out = HERE / "rounds" / args.round / "okun-unemployment.json"
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out.relative_to(ROOT)}: use a new date")
    source = sorted((HERE / "rounds").glob("20*/boe-svar.json"))[-1]
    if source.parent.name > args.round:
        raise SystemExit(f"the GDP round {source.parent.name} is later than {args.round}")
    payload = build(source)
    payload["round_id"] = args.round
    payload["archived_utc"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2) + "\n")
    print(f"archived {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
