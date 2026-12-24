"""Figure 2: free-running (raw, de-seeded) model vs the OBR EFO.

Shows the honest divergence of the raw model (add-factors off, EFO seed
removed) for real GDP, consumption, and household disposable income.
Uses the same de-seeded solve as the calibration scorecard
(obr_macro.calibration_score.raw_solve). ``--from-csv`` redraws the figure from
the committed fig_free_running_data.csv and runs no model.
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from style import BLUE, ORANGE, quarters_axis

HERE = Path(__file__).parent
CODES = ["GDPM", "CONS", "HHDI"]


def solve():
    from obr_macro.calibration_score import END, START, raw_solve
    from obr_macro.data import load_obr_data

    s, _, _, t0, t1 = raw_solve()
    efo = load_obr_data()

    model = s.data.loc[START:END]
    official = efo.loc[START:END]
    out = model[CODES].join(official[CODES], lsuffix="_model", rsuffix="_efo")
    out.to_csv(HERE / "fig_free_running_data.csv")


def main():
    if "--from-csv" not in sys.argv:
        solve()
    data = pd.read_csv(HERE / "fig_free_running_data.csv", index_col=0)
    periods = list(data.index)

    panels = [
        ("GDPM", "Real GDP"),
        ("CONS", "Consumption"),
        ("HHDI", "Household income"),
    ]
    fig, axes = plt.subplots(1, 3, figsize=(8.6, 2.9))
    for ax, (code, label) in zip(axes, panels):
        m = data[f"{code}_model"].values / 1000.0
        o = data[f"{code}_efo"].values / 1000.0
        ax.plot(range(len(periods)), o, color=ORANGE, lw=2.2, label="OBR EFO (Oct 2026)")
        ax.plot(
            range(len(periods)),
            m,
            color=BLUE,
            lw=1.4,
            ls="--",
            marker="o",
            ms=2.5,
            label="Emulator, free-running",
        )
        mape = 100 * np.mean(np.abs(m - o) / o)
        ax.set_title(f"{label} (MAPE {mape:.1f}%)", fontsize=8.5)
        ax.set_ylabel("£bn per quarter, " + ("nominal" if code == "HHDI" else "real"))
        quarters_axis(ax, periods, step=3)
    axes[0].legend(loc="center right", fontsize=7)
    fig.tight_layout()
    fig.savefig(HERE / "fig_free_running.pdf")
    print("wrote fig_free_running.pdf")


if __name__ == "__main__":
    main()
