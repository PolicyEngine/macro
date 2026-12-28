#!/usr/bin/env python3
"""The newest boe-svar round again, with mean CPI inflation tied to 2%.

    python3 forecasts/make_anchored_line.py          # write anchored/<round>.json
    python3 forecasts/make_anchored_line.py --check  # compare, write nothing

An assumption, not the published forecast. The hosted forecast uses fixed
seeds, so this script draws the same simulated paths, checks that their medians
are the archived round's to the last stored digit, and only then reweights them
so that mean four-quarter CPI inflation 12 quarters after the data edge is the
Bank's 2% target (boe_var.long_run_anchor, boe-var-model #66). Any gap between
the two lines is therefore the anchor and not a second set of random draws.

Archived rounds are append-only and are not touched. Needs boe_var at a commit
that has long_run_anchor, and integration/src on the path; CI does not run it,
and forecasts/tests/test_anchored_line.py checks the stored file instead.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = HERE / "anchored"
sys.path.insert(0, str(ROOT / "integration" / "src"))


def build(round_path: Path) -> dict:
    import numpy as np
    from boe_var import analysis, forecast
    from boe_var.long_run_anchor import ANCHOR_HORIZON, CPI_TARGET_PCT, anchor_weights
    from policyengine_macro import core

    archived = json.loads(round_path.read_text())
    est = core._estimate(archived["model"]["draws"])
    y = est["y_full"]
    columns = list(est["df_full"].columns)
    # Same seed, order and horizon as core.svar_forecast.
    rng = np.random.default_rng(1)
    paths, weights = [], []
    for i, (draw, _) in enumerate(est["pairs"]):
        for _ in range(5):
            paths.append(forecast.sample_forecast(
                draw, y, horizons=core._SVAR_MAX_HORIZONS, rng=rng))
            weights.append(est["weights"][i])
    paths, weights = np.asarray(paths), np.asarray(weights)
    rates = [forecast.yoy(np.vstack([y[-4:], p])) for p in paths]
    edge = est["df_full"].index[-1]

    def medians(w) -> dict:
        m = forecast.log_to_simple_pct(analysis.aggregate(rates, weights=w)["median"])
        return {str(edge + h + 1): {
            name: round(float(m[h, columns.index(col)]), 3)
            for name, col in (("cpi", core._COL_CPI), ("gdp", core._COL_GDP))
        } for h in range(len(archived["forecast"]))}

    again = medians(weights)
    gaps = [abs(again[q][v] - row[v]["median"])
            for q, row in archived["forecast"].items() for v in ("cpi", "gdp")]
    if max(gaps) > 0.0011:
        raise SystemExit(f"the archived medians were not reproduced: largest gap {max(gaps):.4f}pp")
    tilted = anchor_weights(paths, y, ANCHOR_HORIZON, weights)
    base = weights / weights.sum()
    return {
        "schema_version": 1,
        "round_id": round_path.parent.name,
        "round_sha256": hashlib.sha256(round_path.read_bytes()).hexdigest(),
        "what": "the archived round's simulated paths, reweighted so that mean four-quarter "
                f"CPI inflation in {edge + ANCHOR_HORIZON} is {CPI_TARGET_PCT:g}%; an assumption, "
                "not the published forecast",
        "units": archived["units"],
        "source": "https://github.com/PolicyEngine/boe-var-model/blob/"
                  "04b46a3880e4e3a59194a10f6d67e0a556215bdb/docs/long_run_anchor.md",
        "target_pct": CPI_TARGET_PCT,
        "anchor_quarter": str(edge + ANCHOR_HORIZON),
        "effective_share_of_paths": round(float((base @ base) / (tilted @ tilted)), 3),
        "median": medians(tilted),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    newest = sorted((HERE / "rounds").glob("20*/boe-svar.json"))[-1]
    text = json.dumps(build(newest), indent=1) + "\n"
    out = OUT / f"{newest.parent.name}.json"
    if args.check:
        same = out.exists() and out.read_text() == text
        print("current" if same else f"stale: {out}")
        return 0 if same else 1
    OUT.mkdir(exist_ok=True)
    out.write_text(text)
    print(f"wrote {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
