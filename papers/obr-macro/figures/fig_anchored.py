"""Figure 1: anchored baseline vs the OBR October 2026 EFO (GDP, consumption).

Runs the anchored solve (add-factors on) over 2025Q1--2027Q4 and plots the
emulator path against the published EFO path. Reproducible:

    ./venv/bin/python fig_anchored.py

with the obr_macro package installed (pip install from the read-only clone of
github.com/PolicyEngine/obr-macroeconomic-model).

``--from-csv`` redraws the figure from the committed fig_anchored_data.csv and
runs no model.
"""

import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from style import BLUE, ORANGE, quarters_axis

HERE = Path(__file__).parent
START, END = "2025Q1", "2027Q4"


def solve():
    from obr_macro.baseline import build
    from obr_macro.data import load_obr_data

    s = build(anchored=True)
    s.solve(START, END)
    efo = load_obr_data()

    model = s.data.loc[START:END]
    official = efo.loc[START:END]
    out = model[["GDPM", "CONS"]].join(
        official[["GDPM", "CONS"]], lsuffix="_model", rsuffix="_efo"
    )
    out.to_csv(HERE / "fig_anchored_data.csv")


def main():
    if "--from-csv" not in sys.argv:
        solve()
    data = pd.read_csv(HERE / "fig_anchored_data.csv", index_col=0)
    periods = list(data.index)

    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.9))
    for ax, code, label in [
        (axes[0], "GDPM", "Real GDP ($GDPM$)"),
        (axes[1], "CONS", "Consumption ($CONS$)"),
    ]:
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
            label="Emulator, anchored",
        )
        mape = 100 * np.mean(np.abs(m - o) / o)
        ax.set_title(f"{label}\nMAPE {mape:.2f}\\%" if False else f"{label}  (MAPE {mape:.2f}%)")
        ax.set_ylabel("£bn per quarter, real")
        quarters_axis(ax, periods)
    axes[0].legend(loc="upper left", fontsize=8)
    fig.tight_layout()
    fig.savefig(HERE / "fig_anchored.pdf")
    print("wrote fig_anchored.pdf")


if __name__ == "__main__":
    main()
