"""Model adapters. Single source of truth for the CLI and the MCP server.

Every public function returns plain dicts/lists that are directly JSON
serialisable.
"""

from __future__ import annotations

import math
import os
import re
import time
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

from policyengine_macro.capabilities import MODELS
from policyengine_macro.number_inputs import read_number_inputs

# Fallback checkout of boe-var-model for svar_summary when the boe_var
# package is not installed; unset means no fallback.
BOE_VAR_REPO_ENV = "POLICYENGINE_MACRO_BOE_VAR_REPO"

# boe_var column names for the two headline series. Resolved to indices by
# name against the loaded dataset's own columns, so an upstream reorder can
# never silently mislabel a series.
_COL_CPI, _COL_GDP = "cpisa", "uk_gdp"


MACRO_SOURCE_URL = "https://github.com/PolicyEngine/macro"

# Model ids recorded by the shock-incidence overlays. They are not registry
# members: each composes a registry member with the microsim, in this repo.
INCIDENCE_OVERLAY_MODEL_IDS = {
    "frbus+microsim": "frb-us",
    "hank+microsim": "us-hank",
    "svar+microsim": "boe-svar",
    "define+microsim": "define-uk",
}


def _package_version(distribution: str) -> str:
    """Installed distribution version, without making provenance optional."""
    try:
        return version(distribution)
    except PackageNotFoundError:
        return "not-installed"


def _provenance(
    *,
    model_id: str,
    distribution: str,
    data_vintage: str,
    baseline: str,
    estimation_sample: str | None = None,
) -> dict:
    """Common model/run provenance returned by every public adapter."""
    package_version = _package_version(distribution)
    # The registry is the one home for each member's repo URL; the composite
    # incidence overlays (frbus+microsim, ...) are code in this repo.
    source_url = MODELS.get(model_id, {}).get("source_url", MACRO_SOURCE_URL)
    revision_env = {
        "obr-macro": "POLICYENGINE_MACRO_SOURCE_REVISION_OBR",
        "boe-svar": "POLICYENGINE_MACRO_SOURCE_REVISION_BOE",
        "frb-us": "POLICYENGINE_MACRO_SOURCE_REVISION_FRB",
        "us-hank": "POLICYENGINE_MACRO_SOURCE_REVISION_HANK",
    }
    source_revision = os.environ.get(revision_env.get(model_id, ""))
    if not source_revision:
        source_revision = f"installed {distribution} {package_version}"
    reproducibility = (
        "Check out the recorded source URL at the recorded source revision, "
        "install the recorded adapter version, and rerun the serialized "
        "request against the recorded baseline and data vintage."
        if re.fullmatch(r"[0-9a-f]{40}", source_revision)
        else
        "Install the recorded package versions and rerun the serialized "
        "request against the recorded baseline and data vintage."
    )
    return {
        "model_id": model_id,
        "package": distribution,
        "package_version": package_version,
        "model_version": package_version,
        "adapter_version": _package_version("policyengine-macro"),
        "source_url": source_url,
        "source_revision": source_revision,
        "data_vintage": data_vintage,
        "baseline_vintage": baseline,
        "baseline": baseline,
        "estimation_sample": estimation_sample,
        "run_at": datetime.now(timezone.utc).isoformat(),
        "reproducibility": reproducibility,
    }


# ---------------------------------------------------------------------------
# Import guards
# ---------------------------------------------------------------------------

def _import_obr():
    try:
        import obr_macro  # noqa: F401
        from obr_macro import run_reform
    except ImportError as e:
        raise ImportError(
            "The OBR emulator package `obr_macro` is not importable. "
            "Install it with: pip install git+https://github.com/PolicyEngine/obr-macroeconomic-model"
        ) from e
    return run_reform


def _import_boe_var():
    try:
        import boe_var  # noqa: F401
        from boe_var import analysis, forecast
        from boe_var.bvar import BVAR
        from boe_var.data import load_data
        from boe_var.identification import ess, identify
    except ImportError as e:
        raise ImportError(
            "The UK SVAR package `boe_var` is not importable. "
            "Install it with: pip install git+https://github.com/PolicyEngine/boe-var-model"
        ) from e
    return analysis, forecast, BVAR, load_data, identify, ess


# ---------------------------------------------------------------------------
# OBR emulator adapters
# ---------------------------------------------------------------------------

# Curated list of commonly shocked exogenous policy variables (from the repo's
# reform_analysis examples and docs).
OBR_VARIABLES = [
    {
        "var": "CGG",
        "description": "Real government consumption",
        "units": "£m per quarter (e.g. 1250 = £5bn/year increase)",
        "investment_closure": False,
        # Measured at obr 9e04a2e (October 2026 EFO, nominal-GDP pin, imports
        # responding, every quarter converged; results/demo_shocks.json row
        # cgg): +1250/qtr moves GDP +1.136bn in the first quarter and +1.147bn
        # in the twelfth, a multiplier of 0.91 to 0.92. With imports held, the
        # default until 26 Dec 2026, it was 1.01 rising to 1.04. Since obr
        # #75 the shock is nominal-consistent by default (run_reform
        # nominal_consistent=True): nominal spending moves by the same cash
        # amount, so borrowing (CGNB) rises by the cash cost, +1.336bn to
        # +1.419bn a quarter. Under the published closure (pin e4d7faa) it was
        # exactly 1.0000 and flat. Either way it is far above the OBR's
        # published 0.45 for public services in year 0 (November 2023),
        # falling to zero by year 5,
        # and the reading must reach MCP callers, not only the website.
        "caveat": (
            "mostly an accounting identity, not a behavioural response: the "
            "shock enters the GDP identity, about a tenth goes on imports (on "
            "an assumed elasticity) and little else moves, so the multiplier "
            "is about 0.91 on impact and 0.92 by the twelfth quarter. The OBR's "
            "published multiplier for "
            "public services is 0.45 in the first year, falling to zero by "
            "year 5 (November 2023), so read this as an upper bound. In the model the shock is "
            "nominal-consistent by default, so borrowing rises by the cash "
            "cost (receipts do not respond)"
        ),
    },
    {
        "var": "TCPRO",
        "description": "Corporation tax (main) rate",
        "units": "rate change in decimal (e.g. -0.05 = 5pp cut from 25% to 20%)",
        "investment_closure": True,
        # Since 2026-08 the closure's anchor add-factors are held in log
        # space (the EViews convention for a dlog equation), so the published
        # equation's own error-correction term gives the deviation a steady
        # state: for a sustained +5pp rise, delta_IF runs £0.24bn at q8,
        # £0.38bn at q12, £0.68bn at q25, approaching a ~£0.96bn/q plateau
        # (obr README at 0e44ec8).
        # The root is slow (~0.958/quarter), so a 12-quarter run captures
        # only ~40% of the full effect — the result's
        # investment_closure_plateau_fraction attr says where a run sits.
        # (Before the fix the deviation compounded 1.21-1.27x per quarter
        # with no steady state; that history lives in the model repo.)
        "caveat": (
            "the response converges to a plateau with a slow root "
            "(~0.958/quarter): a 12-quarter run captures only about 40% of "
            "the full effect, and the result carries "
            "investment_closure_plateau_fraction so a partial response is "
            "not read as the whole one"
        ),
    },
    {
        "var": "R",
        "description": "Bank Rate",
        "units": "percentage points, held each shocked quarter (e.g. 1.0 = +1pp)",
        "investment_closure": False,
        # Measured at obr 9e04a2e (October 2026 EFO; results/demo_shocks.json
        # row bank_rate): +1pp for four quarters gives the figures below. Held
        # for 12 quarters only the large model answers: GDP falls by £93m,
        # £298m, £333m and £351m at q1/q4/q8/q12.
        "caveat": (
            "quote the small_model block, not the rows. It is the OBR's separate "
            "small model: +1pp for a year lowers GDP by up to 0.98% and "
            "inflation by up to 0.30 points. The Bank of England's 1999 ranges "
            "are 0.2-0.35% and 0.2-0.4 points, so the GDP fall is about three "
            "times the Bank's largest figure. It covers rises of up to four quarters. The "
            "rows are the large model's, where business investment and CPI do "
            "not respond, so their GDP fall (about 0.04%) is far too small. Do "
            "not add the two"
        ),
    },
    {
        "var": "HHDI_ADDFACTOR",
        "description": "Household disposable income add-factor (the costing channel)",
        "units": "£m per quarter of revenue raised (positive = household income falls; e.g. 1637.5 = £6.55bn/year)",
        "investment_closure": False,
        # The channel score_reform feeds with the microsimulation's costing.
        # Measured at obr 9e04a2e, imports responding: +1,637.5/qtr lowers real
        # GDP by £379m at q12; GDP per pound raised is 0.151 after a year and
        # 0.264 after three in current prices (0.23 at q12 in real GDP). With
        # imports held: £536m, 0.211, 0.374 and 0.33.
        "caveat": (
            "the one live household channel: income falls by the revenue and "
            "consumption follows. The per-quarter GDP rows are chained-volume "
            "(real) while the shock is current-price revenue, so compare the "
            "OBR's 0.3 income-tax multiplier with gdp_per_revenue_current_price, "
            "not with -delta_gdp/shock"
        ),
    },
    {
        "var": "VREC",
        "description": "VAT receipts (the indirect-tax lever)",
        "units": "£m per quarter of receipts (e.g. 2200 = a 1pp rise in the standard rate)",
        "investment_closure": False,
        # obr results/demo_shocks.json at 9e04a2e (October 2026 EFO, every
        # quarter converged): +2,200/qtr for 12 quarters gives current-price
        # GDP per pound of 0.009 / 0.018 / 0.030 at q1/q4/q12 by default, and
        # 0.175 / 0.345 / 0.638 with price_passthrough=True (CPI up about
        # 0.4%), which holds imports. The OBR's figures: 0.35
        # for VAT (July 2015), 0.33 for any tax in year 0 (November 2023),
        # both fading.
        "caveat": (
            "by default VAT barely reaches GDP: CPI is exogenous in the "
            "OBR's listing, so the tax lands on company profits (about 0.02 "
            "of GDP per pound after a year, against the OBR's 0.35 for VAT "
            "in July 2015 and 0.33 for any tax in November 2023). price_passthrough=True is an opt-in, labelled judgement "
            "overlay that passes the tax into CPI through the listing's own "
            "cost-push weights with the retail markup held (about 0.35 per "
            "pound after a year, still rising after that where the OBR's "
            "fades). It is off by default and is not the shipped listing"
        ),
    },
    {
        "var": "CGIPS",
        "description": "Nominal central government investment (feeds real GGI via the GGIPS/GGIDEF chain)",
        "units": "£m nominal per quarter (e.g. 3000 ≈ £2.5bn real per quarter)",
        "investment_closure": False,
        # Default (demand closure). Measured at obr 0e44ec8 and unchanged at
        # 9e04a2e (October 2026 EFO, nominal-GDP pin, every quarter
        # converged; obr results/site_figures.json at 9e04a2e, run at
        # 84cf020): delta_IF is
        # exactly 0.0 because IF has no live equation; business investment
        # (IBUSX) is the residual of IBUS = IF - GGI - ... (l.84) and falls by
        # exactly -delta GGI (+1500/qtr over 8 quarters from 2026Q1: -1,408 at
        # q4); GDP falls only by the induced consumption (-3.8 at q4).
        # Opt-in (investment_closure=True; obr results/demo_shocks.json at
        # 9e04a2e, run at 84cf020, every quarter converged): the listing's
        # commented-out IF identity (l.86) is live, and +3,000/qtr for 12
        # quarters from 2025Q1 moves GDP +3,075 / +2,901 / +2,903 at
        # q1/q4/q12. The OBR's published capital multiplier is 1.0, tapering.
        "caveat": (
            "under the default closure this channel does not transmit: total "
            "fixed investment (IF) has no live equation and moves exactly "
            "zero, business investment moves only as an accounting offset to "
            "the shock, and any residual GDP effect is not a multiplier. "
            "investment_closure=True is an opt-in, labelled route that "
            "switches on the listing's commented-out IF identity, so real "
            "government investment enters GDP about one for one (identity "
            "passthrough; see that run's caveat). Neither run is a validated "
            "capital-spending multiplier"
        ),
    },
]

# CGIPS under the opt-in investment closure (obr #70). The default caveat
# above says the channel does not transmit, which is false for this run, so
# obr_shock swaps in this one.
_OBR_CGIPS_INVESTMENT_CLOSURE_CAVEAT = (
    "opt-in investment closure: the listing's commented-out IF identity is "
    "live, so real government investment enters total investment and GDP "
    "about one for one. This is identity passthrough, not a validated "
    "multiplier: no taper, no crowding-out, and the nominal-GDP pin is off "
    "under this closure. The OBR's published capital-spending multiplier is "
    "1.0 on impact, tapering to zero"
)

# The length used for Bank Rate when a caller gives none (obr_shock).
_OBR_BANK_RATE_PERIODS = 4

_OBR_NO_OPTION_NOTE = (
    "The nominal_consistent option is not available through this tool."
)

# The change in public borrowing (obr #102). The label says what a figure is
# worth, so it stays in the row with the figures.
_OBR_BORROWING_FIGURES = (
    "delta_psnb_m", "delta_psce_m", "delta_pscr_m", "delta_dep_m",
    "delta_psni_m", "delta_current_deficit_m",
    "delta_ggnb_m", "delta_cgnb_m", "delta_lanb_m",
)
_OBR_BORROWING_BASIS = (
    "£m in that quarter, current prices, shocked run minus baseline. Positive "
    "means more borrowing; spending and receipts are positive when they rise. "
    "null means the model gives no figure, not zero. Receipts never respond "
    "to the economy in this model, so no figure is a full costing."
)

# The model's opt-in indirect-tax price pass-through (obr #60/#70) is defined
# only for these levers and only under the demand closure; run_reform raises
# otherwise. Mirrored here so a bad call fails before the model import.
_OBR_PRICE_PASSTHROUGH_VARS = frozenset({"VREC", "TXFUEL"})


def obr_list_variables() -> list[dict]:
    """Commonly shocked policy variables with descriptions and units."""
    return [dict(v) for v in OBR_VARIABLES]


def _obr_solver_diagnostics(df) -> dict | None:
    """Solver convergence for an OBR result frame, or None if unreported.

    A reported delta is the difference of two Gauss-Seidel solves. Where both
    stall short of tolerance the residual does not cancel, and the leftover
    can be large enough to flip the sign of a quarter under a shock that is
    flat across it. The model records this on the frame; an MCP caller sees
    only JSON, so it has to travel in the payload or it does not exist.
    """
    attrs = getattr(df, "attrs", {})
    if "solver_converged" not in attrs:
        return None  # older obr-macro-model build; nothing to report
    diagnostics = {
        "converged": bool(attrs["solver_converged"]),
        "nonconverged_periods": list(
            attrs.get("solver_nonconverged_periods") or []
        ),
    }
    if attrs.get("solver_warning"):
        diagnostics["warning"] = attrs["solver_warning"]
    return diagnostics


def _obr_result_rows(df) -> list[dict]:
    """run_reform results DataFrame -> plain per-quarter row dicts.

    The borrowing columns come from obr #102; an older model has none and its
    rows are unchanged. A figure the model withholds is NaN there and None
    here, never 0.0.
    """
    rows = [
        {
            "period": str(r.period),
            "delta_gdp_bn": round(float(r.delta_gdp_bn), 4),
            "pct_gdp": round(float(r.pct_gdp), 4),
            "delta_cons_m": round(float(r.delta_cons_m), 1),
            "delta_if_m": round(float(r.delta_if_m), 1),
        }
        for r in df.itertuples()
    ]
    if "borrowing_label" not in df.columns:
        return rows
    for column in _OBR_BORROWING_FIGURES:
        for row, value in zip(rows, _rounded_or_none(df[column], len(rows), 1)):
            row[column] = value
    for column in ("borrowing_label", "borrowing_split_label"):
        for row, value in zip(rows, df[column]):
            row[column] = str(value)
    return rows


def _obr_small_model(df) -> dict:
    """The OBR's small model's answer to a Bank Rate shock.

    ``available`` is False for a rise of more than four quarters, which the
    small model does not cover; ``note`` then says what the rows leave out.
    """
    attrs = getattr(df, "attrs", {}) or {}
    note = attrs.get("small_model_note")
    out = {"available": "small_model_gdp_pct" in df.columns}
    if note:
        out["note"] = str(note)
    if not out["available"]:
        return out
    periods = [str(p) for p in df["period"]]
    for name, column in (
        ("gdp_pct", "small_model_gdp_pct"),
        ("inflation_pp", "small_model_inflation_pp"),
        ("bank_rate_pp", "small_model_bank_rate_pp"),
    ):
        values = _rounded_or_none(df[column], len(df), 3)
        out[name] = values
        if name != "bank_rate_pp":
            peak = max(range(len(values)), key=lambda q: abs(values[q] or 0.0))
            out[f"peak_{name}"] = values[peak]
            out[f"peak_{name}_period"] = periods[peak]
    return out


def _obr_borrowing_note(df) -> dict | None:
    """What the borrowing figures of a run are worth, or None on an older model.

    One shock has one label, so the reasons are given once and not in every
    row. The split label is for general, central and local government
    borrowing: in some runs the public sector figure is right and they are not.
    """
    if "borrowing_label" not in df.columns:
        return None
    first = df.iloc[0]
    return {
        "label": str(first["borrowing_label"]),
        "reason": str(first["borrowing_reason"]),
        "split_label": str(first["borrowing_split_label"]),
        "split_reason": str(first["borrowing_split_reason"]),
        "basis": _OBR_BORROWING_BASIS,
    }


def _rounded_or_none(values, n: int, digits: int = 4) -> list:
    """The first ``n`` per-quarter values, rounded; undefined ones stay None.

    The model marks a quarter where a ratio is undefined with None (or NaN).
    Neither may become a number: JSON has no NaN, and a 0.0 would read as a
    measured zero.
    """
    out = []
    for v in list(values)[:n]:
        if v is None:
            out.append(None)
            continue
        f = float(v)
        out.append(round(f, digits) if math.isfinite(f) else None)
    return out


def obr_shock(
    var: str,
    shock: float,
    periods: int | None = None,
    name: str | None = None,
    investment_closure: bool | None = None,
    price_passthrough: bool = False,
) -> dict:
    """Shock one OBR exogenous variable directly, in model units.

    The escape hatch under score_reform: no PolicyEngine reform translation,
    just a raw additive shock (£m per quarter for CGG/CGIPS/VREC, decimal
    rate change for TCPRO). Runs baseline vs shocked solves and returns
    per-period GDP deltas plus a headline cumulative GDP effect over the
    shocked periods.

    ``investment_closure`` defaults per variable from the curated list
    (e.g. True for TCPRO): a corporation-tax shock without the investment
    closure solves to all-zero deltas, which would read as a misleading
    "no effect" result rather than a mis-specified run. For CGIPS it is an
    opt-in (default False): it switches on the listing's commented-out IF
    identity, so government investment reaches GDP as identity passthrough.

    ``price_passthrough`` (default False) is the model's opt-in, labelled
    overlay for an indirect-tax shock (VREC, TXFUEL): it passes the tax into
    CPI through the listing's own cost-push weights with the retail markup
    held. It is defined only under the demand closure.

    ``periods`` defaults to 12 quarters, and to 4 for Bank Rate: the one-year
    rise the OBR and the Bank of England publish, and the longest the OBR's
    small model covers. For such a run the ``small_model`` block is the answer
    to quote; the rows are the large model's, which leaves most of it out.
    """
    if periods is None:
        periods = _OBR_BANK_RATE_PERIODS if var == "R" else 12
    periods = _bounded_int(
        "periods", periods, _OBR_MIN_PERIODS, _OBR_MAX_PERIODS
    )
    shock = _finite("shock", shock)
    end = _obr_window_end(periods)
    if investment_closure is None:
        known = {v["var"]: v["investment_closure"] for v in OBR_VARIABLES}
        investment_closure = known.get(var, False)
    price_passthrough = bool(price_passthrough)
    if price_passthrough and var not in _OBR_PRICE_PASSTHROUGH_VARS:
        raise ValueError(
            "price_passthrough applies only to an indirect-tax shock "
            f"({', '.join(sorted(_OBR_PRICE_PASSTHROUGH_VARS))}); got var={var!r}"
        )
    if price_passthrough and investment_closure:
        raise ValueError(
            "price_passthrough is defined for the demand closure only; do "
            "not combine it with investment_closure"
        )
    run_reform = _import_obr()
    if name is None:
        name = f"{var} shock {shock:+g}"
    # Forwarded only when asked for, so a default run makes exactly the call
    # it made before the option existed.
    overlays = {"price_passthrough": True} if price_passthrough else {}
    df = run_reform(
        name=name,
        var=var,
        shock=float(shock),
        start=_OBR_START,
        end=end,
        periods=periods,
        investment_closure=bool(investment_closure),
        **overlays,
    )
    rows = _obr_result_rows(df)
    # The TCPRO caveat promises the caller an
    # investment_closure_plateau_fraction so a partial response is not read
    # as the whole one. The model records it on the frame's attrs; carry it
    # into the payload, or the promise goes unkept over MCP, where the
    # frame itself never arrives.
    plateau_fraction = getattr(df, "attrs", {}).get(
        "investment_closure_plateau_fraction"
    )
    shocked = rows[: int(periods)]
    if len(shocked) < int(periods):
        # The cumulative below is labelled "over shock periods"; never let
        # it silently cover fewer quarters than were shocked.
        raise RuntimeError(
            f"OBR solve returned {len(rows)} quarters for a {periods}-quarter "
            f"shock (window {_OBR_START}..{end})"
        )
    peak = max(rows, key=lambda r: abs(r["pct_gdp"]))
    # A lever whose channel is absent or non-convergent must say so in the
    # payload, not only in a docstring nobody reads over MCP. Of the fiscal
    # instruments here exactly one contains behaviour: CGG is mostly an
    # accounting identity (multiplier 0.91 to 0.92, against the OBR's
    # published 0.45), CGIPS does not transmit under the default closure and
    # is identity passthrough under the opt-in investment closure, TCPRO
    # converges only slowly, VAT barely reaches GDP without the opt-in price
    # overlay, and the household-income lever is the only one with a
    # response worth reading.
    caveat = next(
        (v.get("caveat") for v in OBR_VARIABLES if v["var"] == var), None
    )
    if var == "CGIPS" and investment_closure:
        caveat = _OBR_CGIPS_INVESTMENT_CLOSURE_CAVEAT
    result = {
        "name": name,
        "provenance": _provenance(
            model_id="obr-macro",
            distribution="obr-macro-model",
            data_vintage="October 2026 EFO",
            baseline="October 2026 EFO anchored baseline",
        ),
        "var": var,
        "shock": float(shock),
        "periods": int(periods),
        "window": {"start": _OBR_START, "end": end},
        "investment_closure": bool(investment_closure),
        "borrowing": _obr_borrowing_note(df),
        "investment_closure_plateau_fraction": (
            round(float(plateau_fraction), 4)
            if plateau_fraction is not None
            else None
        ),
        "solver": _obr_solver_diagnostics(df),
        "results": rows,
        "cumulative_delta_gdp_bn_over_shock_periods": round(
            sum(r["delta_gdp_bn"] for r in shocked), 3
        ),
        "peak_pct_gdp": peak["pct_gdp"],
        "peak_period": peak["period"],
    }
    if caveat:
        result["caveat"] = caveat
    # The household channel's like-for-like ratio. The rows are chained-volume
    # GDP but the shock is current-price revenue, so the model records both
    # bases on the frame (obr #63/#66); without them an MCP caller can only
    # form -delta_gdp/shock, the real-GDP ratio, and compare it with the
    # OBR's current-price 0.3.
    # The model leaves the ratio undefined (None) in every quarter after the
    # shock ends, where there is no revenue to divide by. Those quarters stay
    # None here so the list lines up with `results` row for row; before 25
    # Nov 2026 float(None) raised, so every household-lever call with fewer
    # shocked quarters than solved ones (periods < 12) failed after the solve.
    attrs = getattr(df, "attrs", {}) or {}
    for key in ("gdp_per_revenue_current_price", "gdp_per_revenue_real"):
        values = attrs.get(key)
        if values is not None:
            result[key] = _rounded_or_none(values, len(rows))
    if attrs.get("gdp_per_revenue_basis_note"):
        result["gdp_per_revenue_basis_note"] = str(attrs["gdp_per_revenue_basis_note"])
    # The model's own labels (obr #70). They live on the frame's attrs, which
    # an MCP caller never sees, so they travel in the payload: an identity
    # passthrough (default CGG, or CGIPS under the opt-in investment closure)
    # or a judgement overlay must not arrive looking like a behavioural
    # result. transmission_note is the model's one-paragraph reading of the
    # channel, set for most levers.
    if attrs.get("mechanical_passthrough"):
        result["mechanical_passthrough"] = True
    # obr #90: a shock to a line of public sector current expenditure whose
    # imposed total was held is absorbed by the listing's subsidy (or
    # procurement) residual, so the borrowing figures are not the effect of
    # the spending change. nominal_consistent_legs names the nominal totals
    # that moved with the shock instead. Absent on older pins, hence .get.
    for key in ("subsidy_residual_warning", "procurement_residual_warning"):
        if attrs.get(key):
            result[key] = str(attrs[key])
    # obr #97: imports are held on their baseline path unless the import
    # overlay is on, so a demand shock's GDP effect has no import leakage.
    # Absent on older pins, hence .get.
    if attrs.get("imports_note"):
        result["imports_note"] = str(attrs["imports_note"])
    # Imports respond by default since 26 December 2026. The model says when
    # they do, on what assumption, and why they are held when they are.
    if attrs.get("import_response") is not None:
        result["import_response"] = bool(attrs["import_response"])
    for key in ("import_response_note", "import_response_off_reason"):
        if attrs.get(key):
            result[key] = str(attrs[key])
    if var == "R":
        small = result["small_model"] = _obr_small_model(df)
        if small["available"]:
            # The peak is what a caller reads first, so it must be the figure
            # the caveat says to quote. The rows stay the large model's.
            result["large_model_peak_pct_gdp"] = result["peak_pct_gdp"]
            result["large_model_peak_period"] = result["peak_period"]
            result["peak_pct_gdp"] = small["peak_gdp_pct"]
            result["peak_period"] = small["peak_gdp_pct_period"]
    if attrs.get("nominal_consistent_legs"):
        result["nominal_consistent_legs"] = [
            str(v) for v in attrs["nominal_consistent_legs"]
        ]
    # obr #88, #100: the model's note on such a run: borrowing rises by the
    # shock, who pays, and what does not respond (companies do not see LATSUB;
    # the EU payments ended, so shocking them is hypothetical). It ends by
    # naming an option this tool does not have, so the last sentence says that.
    if attrs.get("nominal_consistent_note"):
        result["nominal_consistent_note"] = (
            f"{attrs['nominal_consistent_note']} {_OBR_NO_OPTION_NOTE}"
        )
    # obr #95: which borrowing aggregate a shock moved. la_borrowing_identity
    # is a bool and False is the informative value (local authority net
    # borrowing was held on its data path, so LANB and GGNB did not respond),
    # so it is forwarded whenever the model sets it. investment_total_warning
    # says a public investment shock ran with the investment total PSNI held;
    # procurement_offset_* that central government procurement moved to
    # offset a change in government pay, so the central/local split of
    # borrowing is the listing's. Absent on older pins, hence .get.
    if attrs.get("la_borrowing_identity") is not None:
        result["la_borrowing_identity"] = bool(attrs["la_borrowing_identity"])
    for key in ("la_borrowing_note", "investment_total_warning",
                "procurement_offset_note"):
        if attrs.get(key):
            result[key] = str(attrs[key])
    offset = attrs.get("procurement_offset_m")
    if isinstance(offset, dict) and offset:
        result["procurement_offset_m"] = {
            str(name): [round(float(v), 1) for v in list(values)[: len(rows)]]
            for name, values in offset.items()
        }
    # Not on an overlay run: the model's VAT note describes the default
    # ("no price channel"), which the overlay's own note supersedes.
    if attrs.get("transmission_note") and not price_passthrough:
        result["transmission_note"] = str(attrs["transmission_note"])
    if price_passthrough:
        result["price_passthrough"] = True
        if attrs.get("price_passthrough_note"):
            result["price_passthrough_note"] = str(attrs["price_passthrough_note"])
        cpi = (attrs.get("price_passthrough_detail") or {}).get("cpi_pct_delta")
        if cpi is not None:
            result["cpi_pct_delta"] = _rounded_or_none(cpi, len(rows))
    return result


# ---------------------------------------------------------------------------
# FRB/US adapters
# ---------------------------------------------------------------------------

# Optional checkout override for legacy editable installs. Current frbus wheels
# ship their runtime files under frbus/_data and need no repository path.
FRB_REPO_ENV = "POLICYENGINE_MACRO_FRB_REPO"

# The model is only defined out to the LONGBASE horizon. The validation window
# is 2026Q3-2031Q2 (us-frb-model scripts/scenarios.py), 2026Q3 being the first
# projected quarter of the October 2026 LONGBASE; these are the defaults every
# published number uses unless it names another start.
FRBUS_DEFAULT_START = "2026Q3"
FRBUS_DEFAULT_HORIZON = 20  # quarters

# Monetary policy rule selectors. FRB/US picks the rule feeding `rffrule` from a
# family of dmp* dummies; exactly one is switched on. This matters a lot: the
# same shock under a fixed funds rate and under the inertial Taylor rule gives
# materially different answers, because the endogenous policy response is the
# main propagation channel.
FRBUS_POLICY_RULES = {
    "inertial_taylor": {
        "description": "Inertial Taylor rule (dmpintay=1) — the LONGBASE "
                       "default and the rule used in VALIDATION.md",
        "switches": {"dmpintay": 1, "dmptay": 0, "dmpalt": 0, "dmprr": 0,
                     "dmptlr": 0, "dmpex": 0},
        "exogenize": [],
        # Each rule reads its own add-error; a shock to another rule's error
        # term is silently inert (see _frbus_check_rule_lever).
        "shock_lever": "rffintay_aerr",
    },
    "taylor": {
        "description": "Non-inertial (contemporaneous) Taylor rule (dmptay=1)",
        "switches": {"dmpintay": 0, "dmptay": 1, "dmpalt": 0, "dmprr": 0,
                     "dmptlr": 0, "dmpex": 0},
        "exogenize": [],
        "shock_lever": "rfftay_aerr",
    },
    "fixed_funds_rate": {
        "description": "Funds rate held on its baseline path (rff exogenized) "
                       "— no endogenous monetary response, so fiscal "
                       "multipliers are markedly larger",
        "switches": {},
        "exogenize": ["rff"],
        "shock_lever": None,
    },
}

# Headline series always returned, with how a deviation from baseline is
# meaningful for each. "pct" = percent difference in the level; "pp" = simple
# difference, already in percentage points in model units.
FRBUS_HEADLINE = {
    "xgdp": ("pct", "Real GDP, % deviation from baseline"),
    "lur": ("pp", "Unemployment rate, pp deviation from baseline"),
    "picxfe": ("pp", "Core PCE inflation (annual rate), pp deviation"),
    "pcpi": ("pct", "CPI price level, % deviation from baseline"),
    "rff": ("pp", "Federal funds rate, pp deviation from baseline"),
}

# Curated shockable levers. UNITS ARE THE TRAP HERE and are stated per entry:
# FRB/US behavioural equations are written in a mix of levels, rates and
# log-differences, so the add-error `<var>_aerr` inherits the units of ITS
# equation's left-hand side. egfe's equation is in log-differences, so
# egfe_aerr is in log points of quarterly growth, NOT billions of dollars —
# passing 10 there (as if it were $10bn) diverges the Newton solver.
FRBUS_VARIABLES = [
    {
        "var": "rffintay_aerr",
        "description": "Add-error on the inertial Taylor rule — the standard "
                       "monetary policy shock (vendor demos/example1.py)",
        "units": "percentage points on the funds rate, PER SHOCKED PERIOD "
                 "(1.0 = 100bp). With periods>1 the add-factors stack: "
                 "shock=1.0, periods=4 peaks near +3pp on the funds "
                 "rate, not +1pp — set periods=1 for a one-quarter "
                 "100bp move.",
        "typical_shock": 1.0,
        "requires_policy_rule": "inertial_taylor",
    },
    {
        "var": "rfftay_aerr",
        "description": "Add-error on the non-inertial Taylor rule — the "
                       "monetary policy shock when policy_rule='taylor'",
        "units": "percentage points on the funds rate, PER SHOCKED PERIOD "
                 "(1.0 = 100bp). This rule has no lag of the funds rate, so "
                 "the add-factor does not stack: shock=1.0, periods=4 puts "
                 "the funds rate +1.00pp above baseline in the first "
                 "quarter and then lower as the rule responds (+0.81, "
                 "+0.71, +0.55pp), never above +1pp. The inertial rule's "
                 "lever (rffintay_aerr) does stack.",
        "typical_shock": 1.0,
        "requires_policy_rule": "taylor",
    },
    {
        "var": "egfe_aerr",
        "description": "Add-error on federal government purchases (defence + "
                       "non-defence consumption and investment)",
        "units": "LOG POINTS of quarterly growth in egfe (0.01 ~ a 1% higher "
                 "level of federal purchases; egfe is ~4.5% of real GDP, so 0.01 "
                 "is roughly 0.045% of GDP). NOT billions of dollars — a "
                 "shock of order 1 or more diverges the solver."
                 " PER SHOCKED PERIOD: with periods>1 the add-errors accumulate through the equation's own lags, so the realised move exceeds one period's shock: 0.01 held for periods=4 lifts egfe 2.9% by the fourth quarter. The realised lever path is returned in the results.",
        "typical_shock": 0.01,
        "requires_policy_rule": None,
    },
    {
        "var": "egse_aerr",
        "description": "Add-error on state and local government purchases",
        "units": "log points of quarterly growth in egse (0.01 ~ a 1% higher "
                 "level of S&L purchases after one period)."
                 " PER SHOCKED PERIOD: with periods>1 the add-errors accumulate through the equation's own lags, so the realised move exceeds one period's shock: 0.01 held for periods=4 lifts egse 3.7% by the fourth quarter. The realised lever path is returned in the results.",
        "typical_shock": 0.01,
        "requires_policy_rule": None,
    },
    {
        "var": "trp_aerr",
        "description": "Add-error on the personal income tax rate",
        "units": "decimal rate change (0.01 = a 1 percentage point rise in the "
                 "effective personal tax rate on impact)."
                 " PER SHOCKED PERIOD: with periods>1 the add-errors accumulate through the equation's own lags, so the realised move exceeds one period's shock: 0.01 held for periods=4 raises trp 2.3pp by the fourth quarter. The realised lever path is returned in the results.",
        "typical_shock": 0.01,
        "requires_policy_rule": None,
    },
    {
        "var": "trci_aerr",
        "description": "Add-error on the corporate income tax rate",
        "units": "decimal rate change (0.01 = a 1pp rise in the effective "
                 "corporate tax rate on impact)."
                 " PER SHOCKED PERIOD: with periods>1 the add-errors accumulate through the equation's own lags, so the realised move exceeds one period's shock: 0.01 held for periods=4 raises trci 2.95pp by the fourth quarter. The realised lever path is returned in the results.",
        "typical_shock": 0.01,
        "requires_policy_rule": None,
    },
    {
        "var": "ecnia_aerr",
        "description": "Add-error on aggregate consumption — a direct demand "
                       "shock",
        "units": "log points of quarterly consumption growth (0.01 ~ 1% higher "
                 "consumption after one period; large, since consumption is "
                 "~68% of GDP)."
                 " PER SHOCKED PERIOD: with periods>1 the add-errors accumulate through the equation's own lags, so the realised move exceeds one period's shock: 0.01 held for periods=4 lifts consumption 4.2% by the fourth quarter, and a one-period shock barely decays (1.06% on impact, 1.00% in the fourth quarter). The realised lever path is returned in the results.",
        "typical_shock": 0.01,
        "requires_policy_rule": None,
    },
    {
        "var": "ebfi_aerr",
        "description": "Add-error on business fixed investment",
        "units": "log points of quarterly BFI growth (0.01 ~ 1.0% higher BFI "
                 "in the shocked quarter only: the response keeps building "
                 "after a one-period shock, to 1.80% in the fourth quarter)."
                 " PER SHOCKED PERIOD: with periods>1 the add-errors accumulate through the equation's own lags, so the realised move exceeds one period's shock: 0.01 held for periods=4 lifts BFI 5.95% by the fourth quarter. The realised lever path is returned in the results.",
        "typical_shock": 0.01,
        "requires_policy_rule": None,
    },
    {
        "var": "poil_aerr",
        "description": "Add-error on the price of imported oil (an identity, "
                       "poil = poilr*pxb + poil_aerr) — an oil-price shock",
        "units": "US dollars per barrel added to the oil price LEVEL (+10 is "
                 "about +10% of the baseline price in 2026Q3, $101, and was "
                 "about +15% in 2026Q1, at $66). The effect on prices depends "
                 "on that baseline price: the same +$10 is a smaller "
                 "percentage rise when oil is dearer. An identity, so it "
                 "does not stack over periods: periods=4 holds the price "
                 "+$10 for four quarters.",
        "typical_shock": 10.0,
        "requires_policy_rule": None,
    },
]

_FRBUS_VAR_INDEX = {v["var"]: v for v in FRBUS_VARIABLES}

# Cache the compiled model + its add-factored baseline. Building an Frbus
# instance symbolically differentiates 284 equations (~0.7s one-off) and
# init_trac costs ~2.3s, so caching per (policy_rule, start, end) makes every
# repeat call in a warm container a bare ~0.3s solve.
_FRBUS_BASELINE_CACHE: dict[tuple[str, str, str], tuple] = {}


def _portable_path(path) -> str:
    """A filesystem path safe to return from a hosted tool.

    Results travel to users, so a path under someone's home directory is
    shortened to ``~/...`` rather than naming the account it was built on.
    """
    text = str(path)
    home = os.path.expanduser("~")
    if home not in ("", "/") and (text == home or text.startswith(home + os.sep)):
        return "~" + text[len(home):]
    return re.sub(r"^/(?:Users|home)/[^/]+(?=/|$)", "~", text)


def _import_frbus():
    try:
        import frbus  # noqa: F401
        from frbus import Frbus, load_data
    except ImportError as e:
        raise ImportError(
            "The FRB/US package `frbus` is not importable. "
            "Install it with: pip install git+https://github.com/PolicyEngine/us-frb-model"
        ) from e
    return frbus, Frbus, load_data


def _frbus_repo() -> Path:
    """Locate a legacy checkout holding vendor/ (model.xml + LONGBASE.TXT).

    Current frbus wheels expose packaged data through ``_frbus_paths``. This
    fallback remains for older editable installs and explicit repository
    overrides.
    """
    env = os.environ.get(FRB_REPO_ENV)
    candidates = []
    if env:
        candidates.append(Path(env))
    frbus_mod, _, _ = _import_frbus()
    candidates.append(Path(frbus_mod.__file__).resolve().parents[2])
    for root in candidates:
        if (root / "vendor" / "pyfrbus_package" / "models" / "model.xml").exists():
            return root
    raise FileNotFoundError(
        "Could not locate the us-frb-model checkout containing "
        "vendor/pyfrbus_package/models/model.xml (tried: "
        f"{', '.join(str(c) for c in candidates)}). Upgrade frbus to a wheel "
        f"that includes package data, install it editably, or set {FRB_REPO_ENV}."
    )


def _frbus_paths() -> tuple[str, str]:
    """Resolve (model.xml path, LONGBASE.TXT path).

    Prefers the packaged-data accessors added to the frbus package
    (``frbus.default_model_path()`` / ``frbus.default_data_path()``, which
    look in frbus/_data/ and fall back to the repo vendor/ dir for editable
    installs). An explicit POLICYENGINE_MACRO_FRB_REPO env override, or an
    older frbus without the accessors, falls back to the checkout-based
    ``_frbus_repo()`` resolution.
    """
    if not os.environ.get(FRB_REPO_ENV):
        try:
            frbus_mod, _, _ = _import_frbus()
            model_path = str(frbus_mod.default_model_path())
            data_path = str(frbus_mod.default_data_path())
            if Path(model_path).exists() and Path(data_path).exists():
                return model_path, data_path
        except (ImportError, AttributeError):
            pass  # older frbus without the accessors
        except Exception as e:  # frbus.MissingDataError, without importing it
            if type(e).__name__ != "MissingDataError":
                raise
    repo = _frbus_repo()
    return (
        str(repo / "vendor" / "pyfrbus_package" / "models" / "model.xml"),
        str(repo / "vendor" / "data_only_package" / "LONGBASE.TXT"),
    )


# An extra series asked for through ``variables`` used to be reported as a
# % deviation whatever it was, so a 10-year yield came back as "% of the
# rate" (a +30bp move on a 4% yield read as +7.5). The model's own
# definitions say which series are rates, ratios or growth rates; those are
# reported in pp like the headline rff/lur/picxfe.
_FRBUS_PP_DEFINITION = re.compile(
    r"\b(rate|rates|yield|ratio|percent change|first diff)\b", re.I
)
_FRBUS_LEVEL_DEFINITION = re.compile(r"exchange rate", re.I)
_FRBUS_DEFINITIONS: dict[str, str] | None = None


def _frbus_definitions() -> dict[str, str]:
    """{variable: definition} from the FRB/US model.xml, cached; {} if absent."""
    global _FRBUS_DEFINITIONS
    if _FRBUS_DEFINITIONS is None:
        import xml.etree.ElementTree as ET

        try:
            root = ET.parse(_frbus_paths()[0]).getroot()
            _FRBUS_DEFINITIONS = {
                (v.findtext("name") or "").strip():
                    " ".join((v.findtext("definition") or "").split())
                for v in root.iter("variable")
            }
        except (OSError, ET.ParseError, ImportError):
            _FRBUS_DEFINITIONS = {}
    return _FRBUS_DEFINITIONS


def _frbus_series_mode(var: str, definition: str | None) -> tuple[str, str]:
    """(mode, meaning) for a reported series; mode 'pp' or 'pct'."""
    if var in FRBUS_HEADLINE:
        return FRBUS_HEADLINE[var]
    label = f"{var} ({definition})" if definition else var
    if definition and _FRBUS_PP_DEFINITION.search(definition) and not \
            _FRBUS_LEVEL_DEFINITION.search(definition):
        return "pp", (
            f"{label}, level deviation from baseline in the series' own "
            "units (pp for rates quoted in percent, such as interest rates; "
            "decimal for tax rates and ratios stored as fractions)"
        )
    return "pct", f"{label}, % deviation from baseline"


def _frbus_period(value, *, argument: str):
    import pandas as pd

    try:
        return pd.Period(str(value), freq="Q")
    except Exception as e:
        raise ValueError(
            f"{argument} must be a quarter like '2026Q1', got {value!r}"
        ) from e


def _frbus_baseline(policy_rule: str, start, end):
    """Compiled model + add-factored baseline that solves to LONGBASE exactly.

    "Exactly" is the point and also the whole content of it: init_trac sets
    each add-factor to minus that equation's residual at the input data, so
    the baseline solve is algebraically the identity on whatever it was
    tracked to. The 7.3e-12 residual is a software check, not evidence about
    the economy -- the same gate passes at 9.0e-9 on randomly scrambled data.
    What it buys us here is the thing that matters: every reported number is a
    deviation from THAT baseline, so the shock is the only thing moving.
    """
    key = (policy_rule, str(start), str(end))
    if key in _FRBUS_BASELINE_CACHE:
        return _FRBUS_BASELINE_CACHE[key]

    _, Frbus, load_data = _import_frbus()
    model_xml, longbase = _frbus_paths()
    data = load_data(longbase)
    model = Frbus(model_xml)

    spec = FRBUS_POLICY_RULES[policy_rule]
    # Standard demo fiscal configuration: surplus-ratio targeting, so the
    # solve has a stable long-run fiscal anchor instead of drifting debt.
    data.loc[start:end, "dfpdbt"] = 0
    data.loc[start:end, "dfpsrp"] = 1
    for switch, value in spec["switches"].items():
        data.loc[start:end, switch] = value
    if spec["exogenize"]:
        model.exogenize(list(spec["exogenize"]))

    with_adds = model.init_trac(start, end, data)
    _FRBUS_BASELINE_CACHE[key] = (model, with_adds)
    return model, with_adds


def _frbus_check_rule_lever(var: str, policy_rule: str) -> None:
    """Refuse a shock that the chosen policy rule makes silently inert.

    `rffintay_aerr` only enters `rffrule` when dmpintay=1. Under 'taylor' or
    'fixed_funds_rate' it is still a valid column, the solve still converges,
    and every response is exactly zero — which reads as "monetary policy has
    no effect" rather than "you shocked a disconnected term". Same failure mode
    as the OBR emulator's investment_closure trap, so it gets the same
    treatment: a loud error, not a plausible-looking zero.
    """
    entry = _FRBUS_VAR_INDEX.get(var)
    required = entry and entry.get("requires_policy_rule")
    if required and required != policy_rule:
        alt = FRBUS_POLICY_RULES[policy_rule]["shock_lever"]
        hint = (
            f"under policy_rule={policy_rule!r} the corresponding lever is "
            f"{alt!r}"
            if alt else
            f"policy_rule={policy_rule!r} holds the funds rate on its baseline "
            "path, so no monetary-rule add-error can move it; shock a fiscal "
            "or demand lever instead to see multipliers under fixed rates"
        )
        raise ValueError(
            f"{var!r} only feeds the policy rule when "
            f"policy_rule={required!r}; with policy_rule={policy_rule!r} it is "
            f"disconnected and every response would solve to exactly zero. "
            f"Either pass policy_rule={required!r}, or {hint}."
        )


def frbus_list_variables() -> list[dict]:
    """Shockable FRB/US levers with descriptions, units and policy-rule needs."""
    return [dict(v) for v in FRBUS_VARIABLES]


def frbus_shock(
    var: str,
    shock: float,
    start: str = FRBUS_DEFAULT_START,
    periods: int = 1,
    horizon: int = FRBUS_DEFAULT_HORIZON,
    policy_rule: str = "inertial_taylor",
    variables: list[str] | None = None,
    name: str | None = None,
) -> dict:
    """Shock one FRB/US exogenous variable or add-factor and return the IRFs.

    The FRB/US analogue of obr_shock: a raw shock in model units, with no
    PolicyEngine reform translation (there is deliberately no such bridge —
    see score_reform). Solves an add-factored baseline that reproduces
    LONGBASE exactly, then the same model with the shock applied, and returns
    per-quarter deviations for the headline series plus anything in
    ``variables``.

    Units differ per lever and are NOT interchangeable — call
    frbus_list_variables first. ``periods`` is how many quarters from ``start``
    the shock is held (1 = a single-quarter impulse, the vendor demo).
    """
    import pandas as pd

    if policy_rule not in FRBUS_POLICY_RULES:
        raise ValueError(
            f"policy_rule must be one of {tuple(FRBUS_POLICY_RULES)}, "
            f"got {policy_rule!r}"
        )
    periods, horizon = int(periods), int(horizon)
    shock = _finite("shock", shock)
    if periods < 1:
        raise ValueError(f"periods must be >= 1, got {periods}")
    if horizon < periods:
        raise ValueError(
            f"horizon ({horizon}) must be at least periods ({periods})"
        )
    _frbus_check_rule_lever(var, policy_rule)

    start_p = _frbus_period(start, argument="start")
    end_p = start_p + horizon - 1
    model, with_adds = _frbus_baseline(policy_rule, start_p, end_p)

    if var not in with_adds.columns:
        known = ", ".join(sorted(v["var"] for v in FRBUS_VARIABLES))
        raise ValueError(
            f"{var!r} is not a column of the FRB/US dataset. Curated levers: "
            f"{known} (see frbus_list_variables). Endogenous variables cannot "
            "be shocked directly — shock their add-error '<var>_aerr' instead, "
            "because the equation would otherwise just overwrite the level."
        )

    for extra in variables or []:
        if extra not in with_adds.columns:
            raise ValueError(f"requested variable {extra!r} is not in the model")

    shocked = with_adds.copy()
    shock_end = start_p + periods - 1
    shocked.loc[start_p:shock_end, var] += float(shock)
    try:
        sim = model.solve(start_p, end_p, shocked)
    except Exception as e:
        entry = _FRBUS_VAR_INDEX.get(var)
        units = f" Units for {var}: {entry['units']}" if entry else ""
        raise ValueError(
            f"the FRB/US Newton solver failed for a {shock:+g} shock to {var!r} "
            f"({e}). This is almost always a shock that is far too large for "
            f"the variable's units.{units}"
        ) from e

    wanted = list(FRBUS_HEADLINE)
    # Return the realised path of the shocked variable itself, so a caller
    # sees what the add-error did once the equation's lags stacked it
    # (issue #212): trp_aerr=0.01 over 4 periods ends near +2.4pp, not +1pp.
    lever = var[:-len("_aerr")] if var.endswith("_aerr") else None
    if lever and lever in with_adds.columns and lever not in wanted:
        wanted.append(lever)
    for extra in variables or []:
        if extra not in with_adds.columns:
            raise ValueError(f"requested variable {extra!r} is not in the model")
        if extra not in wanted:
            wanted.append(extra)

    index = pd.period_range(start_p, end_p, freq="Q")
    definitions = _frbus_definitions() if (
        len(wanted) > len(FRBUS_HEADLINE) or var not in _FRBUS_VAR_INDEX
    ) else {}
    modes = {v: _frbus_series_mode(v, definitions.get(v)) for v in wanted}
    series: dict[str, list[float]] = {}
    for v in wanted:
        mode = modes[v][0]
        base, new = with_adds.loc[start_p:end_p, v], sim.loc[start_p:end_p, v]
        if mode == "pct":
            delta = 100.0 * (new / base - 1.0)
        else:
            delta = new - base
        series[v] = [round(float(x), 6) for x in delta]

    rows = [
        {"period": str(p), **{v: series[v][i] for v in wanted}}
        for i, p in enumerate(index)
    ]

    def _peak(values):
        best = max(range(len(values)), key=lambda i: abs(values[i]))
        return {"value": values[best], "period": str(index[best])}

    peaks = {v: _peak(series[v]) for v in wanted}

    result = {
        "name": name or f"{var} shock {shock:+g}",
        "provenance": _provenance(
            model_id="frb-us",
            distribution="frbus",
            data_vintage="October 2026 LONGBASE",
            baseline="Federal Reserve October 2026 LONGBASE",
        ),
        "var": var,
        "shock": float(shock),
        "units": _FRBUS_VAR_INDEX.get(var, {}).get("units") or (
            "uncurated lever: the units of "
            + (f"{lever!r} ({definitions.get(lever)})" if lever and
               definitions.get(lever) else repr(var))
            + "'s own equation (levels, rates or log-differences); an "
            "add-error on an equation with lags stacks over periods>1 — "
            "read the realised path in the results"
        ),
        "start": str(start_p),
        "periods": periods,
        "horizon": horizon,
        "policy_rule": policy_rule,
        "policy_rule_description": FRBUS_POLICY_RULES[policy_rule]["description"],
        "expectations": "VAR (backward-looking); this tool does not expose the package's opt-in MCE",
        "series_meaning": {v: modes[v][1] for v in wanted},
        "results": rows,
        "peaks": peaks,
    }

    # A converged solve in which nothing moves is a mis-specified experiment,
    # not a finding. The rule/lever guard catches the common case up front;
    # this catches the rest (e.g. a shock of 0, or a lever that happens to be
    # disconnected under the chosen configuration).
    if all(abs(peaks[v]["value"]) < 1e-9 for v in FRBUS_HEADLINE):
        result["warning"] = (
            f"every headline response is numerically zero: the {shock:+g} shock "
            f"to {var!r} did not propagate under policy_rule={policy_rule!r}. "
            "Treat this as a mis-specified experiment, not as evidence of no "
            "effect. Check the lever and its units with frbus_list_variables."
        )
    return result


def frbus_summary() -> dict:
    """Static metadata and validation provenance for the FRB/US member.

    No solve: reports what the model is and how it was validated. Effectively
    instant, except that the first call in a fresh process pays the one-off
    ~3s import of frbus and its scipy/sympy stack via _frbus_repo().
    The figures come from the model repo's VALIDATION.md and are the numbers
    its CI gates on; they are stated here so a caller can see the provenance
    without leaving the tool surface.
    """
    out = {
        "model": "FRB/US (VAR expectations)",
        "implementation": "frbus — PolicyEngine/us-frb-model, a from-scratch "
                          "numpy/scipy/sympy reimplementation",
        "upstream": "Federal Reserve Board FRB/US; model.xml, LONGBASE.TXT and "
                    "the pyfrbus reference implementation are public domain",
        "equations": 284,
        "equation_note": "284 endogenous variables solved simultaneously per "
                         "period by a damped Newton method with an analytic "
                         "sparse Jacobian (xtol=1e-8)",
        "data_vintage": "October 2026 LONGBASE",
        "expectations": "VAR (backward-looking) in every hosted tool. The "
                        "pinned package also supports opt-in MCE (model-"
                        "consistent expectations, Frbus(path, mce=...), "
                        "gated against the Board's pyfrbus at < 1e-6), but "
                        "no hosted tool exposes them",
        "default_window": f"{FRBUS_DEFAULT_START} + {FRBUS_DEFAULT_HORIZON} quarters",
        "policy_rules": [
            {"rule": k, "description": v["description"],
             "shock_lever": v["shock_lever"]}
            for k, v in FRBUS_POLICY_RULES.items()
        ],
        "validation": {
            "tracking_invariant": {
                "metric": "max abs error, all 284 endogenous variables x 20 "
                          "quarters, baseline solve vs LONGBASE after init_trac",
                "value": 7.3e-12,
                "gate": 1e-8,
                # Served alongside the number because a consumer reading
                # validation off this payload would otherwise take the
                # smallest figure here as the strongest evidence, when it is
                # the only one that carries none.
                "is_evidence": False,
                "caveat": (
                    "NOT evidence about the economy. init_trac sets each "
                    "add-factor to minus that equation's residual at the "
                    "input data, so the solve is algebraically the identity "
                    "on whatever it was tracked to -- for any input. The "
                    "model repo gates the demonstration: the same check "
                    "passes at 9.0e-9 on a baseline whose every series has "
                    "been scrambled by a random factor, with every "
                    "accounting identity destroyed. It gates the software. "
                    "Read vs_vendor_pyfrbus and monetary_tightening_properties "
                    "instead; the fiscal multipliers are on the site's "
                    "/frb-us/validation page, not in this payload."
                ),
            },
            "vs_vendor_pyfrbus": {
                "metric": "max abs difference vs the Fed's pyfrbus 1.0.0 on the "
                          "100bp rffintay_aerr experiment, all endos x 20 quarters",
                "value": 1.4e-8,
                "gate": 1e-6,
                "note": "pyfrbus 1.1.1 differs from pyfrbus 1.0.0 by 1.4e-8 and "
                        "this implementation differs from 1.1.1 by 1.8e-8 — "
                        "the same order of magnitude as the Fed's own two "
                        "releases differ from each other, and all far inside "
                        "the 1e-6 gate, so the residual is solver tolerance, "
                        "not semantics",
            },
            "monetary_tightening_properties": {
                "shock": "100bp rffintay_aerr, 2026Q3, inertial Taylor rule",
                "rff_impact_pp": 1.0,
                # us-frb-model results/site_numbers.json at the pin (October
                # 2026 LONGBASE, shock in 2026Q3): -0.5522, +0.2811,
                # -0.0340. From 2026Q1 they are -0.5554, +0.2758, -0.0336.
                "xgdp_trough_pct": -0.55,
                "lur_peak_pp": 0.28,
                "picxfe_trough_pp": -0.034,
                "note": "consistent with the published FRB/US VAR simulation "
                        "properties (output falls a few tenths to ~1% after "
                        "~2 years; unemployment rises ~0.1-0.3pp)",
            },
        },
        "reform_bridge": (
            "NONE. There is deliberately no PolicyEngine-reform bridge for "
            "FRB/US: no mapping exists today from a PolicyEngine US reform to "
            "FRB/US fiscal levers, and inventing one would produce "
            "plausible-looking wrong numbers. score_reform rejects "
            "model='frbus'; frbus_shock (raw variable shocks in model units) "
            "is the supported entry point."
        ),
    }
    try:
        out["source"] = _portable_path(Path(_frbus_paths()[0]).parent)
    except Exception as e:  # frbus not installed: metadata is still useful
        out["source_error"] = str(e)
    out["provenance"] = _provenance(
        model_id="frb-us",
        distribution="frbus",
        data_vintage="October 2026 LONGBASE",
        baseline="Federal Reserve LONGBASE tracking baseline",
    )
    return out


# ---------------------------------------------------------------------------
# US HANK adapters
# ---------------------------------------------------------------------------
#
# us_hank (PolicyEngine/us-hank-model) is a partial replication of the
# two-asset HANK of Auclert, Bardóczy, Rognlie & Straub (Econometrica 2021),
# solved in the sequence space at the paper's asset grids (nB=50, nA=70; the
# third grid, nK=50, is from the authors' toolkit notebook). It scores
# STYLIZED shocks (monetary / fiscal spending / productivity AR(1) paths),
# not detailed tax reforms, and it is NOT a forecaster: IRFs are linear
# deviations around a calibrated steady state. Distributional outputs are
# first-order approximations built from steady-state policies.

# Model variants. 'two_asset' is the paper model; 'one_asset' is a fast
# textbook variant with no capital (no investment IRF, no fiscal instrument).
HANK_VARIANTS = ("two_asset", "one_asset")

# The internal IRF length. The GE Jacobian is a T x T object solved once per
# (variant); 300 matches the model package's default and is long enough that
# truncation error at any reported horizon is negligible. Fixed rather than
# caller-set so the expensive jacobian is computed exactly once per variant.
HANK_T = 300

HANK_DEFAULT_HORIZON = 20  # quarters reported (5 years), matching frbus

# Curated shock catalogue: the HANK analogue of FRBUS_VARIABLES. Units differ
# per kind and are stated per entry; there is deliberately no transfer or
# tax-rate instrument (the labor tax is endogenous — a G shock is implicitly
# tax-financed), so such requests are rejected upstream with an explanation.
HANK_SHOCK_KINDS = [
    {
        "kind": "monetary",
        "input": "rstar",
        "description": "Taylor-rule intercept (monetary policy) shock",
        "units": "level change in the intercept of the QUARTERLY nominal "
                 "Taylor rule; the policy rate itself is returned as the "
                 "series i and does not move one for one: about -13bp on "
                 "impact for -0.0025 at persistence 0.61 (pinned in "
                 "us-hank-model #18), and it depends on the persistence. At the "
                 "default persistence of 0.61 an easing lowers the policy "
                 "rate in two_asset. Above about 0.75 a negative size (an "
                 "easing) RAISES the policy rate on impact (about +25bp a "
                 "quarter for -0.0025 at 0.9) while the ex-ante real rate "
                 "falls and output rises (us-hank-model #22; one_asset "
                 "changes sign lower, between 0.55 and 0.6, so there it "
                 "rises at the default too). -0.0025 is a "
                 "25bp-per-quarter intercept shift, about 100bp annualised; "
                 "for a 25bp annualised intercept shift use -0.000625. "
                 "The r and pi responses are quarterly rates too: multiply "
                 "by 4 to compare with FRB/US or BoE annual rates",
        "typical_size": -0.0025,
        "variants": ["two_asset", "one_asset"],
    },
    {
        "kind": "fiscal_spending",
        "input": "G",
        "description": "Real government spending shock, implicitly financed "
                       "by the endogenous labor tax (the fiscal block "
                       "balances the budget)",
        "units": "level change in G; steady-state Y = 1, so 0.01 = 1% of "
                 "steady-state GDP on impact",
        "typical_size": 0.01,
        "variants": ["two_asset"],
    },
    {
        "kind": "productivity",
        "input": "Z",
        "description": "Total factor productivity shock",
        "units": "level change in Z around its steady-state value "
                 "(a LEVEL change, so the percent TFP shock depends on the "
                 "variant: two_asset steady-state Z is 0.468, so 0.01 is a "
                 "~2.1% TFP improvement, not 1%; one_asset steady-state Z "
                 "is 1, so 0.01 is 1% of TFP)",
        "typical_size": 0.01,
        "variants": ["two_asset", "one_asset"],
    },
]

_HANK_KIND_INDEX = {k["kind"]: k for k in HANK_SHOCK_KINDS}

# Series meaning per variant. Y/C/I/w/N are % deviations from steady state;
# pi/r are level deviations of QUARTERLY rates in percentage points. w and N
# are not in the model package's shock() output; hank_shock computes them
# from the same GE sequence-space Jacobian (they are solved unknowns/outputs
# in both variants) so the macro->micro incidence layer has a pre-tax wage
# and labor path to build on.
HANK_HEADLINE = {
    "Y": "Output, % deviation from steady state",
    "C": "Aggregate consumption, % deviation from steady state",
    "I": "Investment, % deviation from steady state (two_asset only)",
    "pi": "Inflation (quarterly rate), pp deviation from steady state",
    "r": "Ex-post real return on liquid assets (quarterly rate), pp "
         "deviation from steady state: r_t = (1 + i_{t-1})/(1 + pi_t) - 1, "
         "so quarter 0 moves only with the inflation surprise and a policy "
         "rate move shows from quarter 1 (not the ex-ante real rate)",
    "w": "Pre-tax real wage, % deviation from steady state",
    "N": "Labor, % deviation from steady state",
    # The financing. The DAG holds bond supply fixed, so a G shock is paid
    # for by this tax path period by period; the package returns it, and a
    # spending IRF read without it invites a deficit-financed reading.
    "tax": "Labour tax rate, pp deviation from steady state (the budget-"
           "balancing financing of the shock)",
    "labour_income_post_tax": "Labour income after the labour tax, "
                              "(1 - tax) * w * N, % deviation from steady "
                              "state",
    # The Taylor-rule outcome. A monetary shock moves the rule's intercept
    # (rstar), not the rate; i = rstar + phi * pi, so the rate the rule sets
    # is a different number from the shock and has to be read, not assumed.
    "i": "Nominal policy rate (quarterly rate), pp deviation from steady "
         "state: the Taylor-rule outcome, not the intercept shock",
}

# Cache the steady state + GE jacobian per (variant, T). The steady state
# takes ~13s and the jacobian ~5s at production grids; with both cached every
# repeat IRF is a matrix-vector product and effectively instant. The us_hank
# package keeps its own module-level cache too, but this one also pins the
# (ss, G) pair the adapters report against, keyed the same way as
# _FRBUS_BASELINE_CACHE.
_HANK_CACHE: dict[tuple[str, int], tuple] = {}


def _import_us_hank():
    try:
        import us_hank  # noqa: F401
        from us_hank import distributional, model, one_asset
    except ImportError as e:
        raise ImportError(
            "The US HANK package `us_hank` is not importable. Install it "
            "with: pip install git+https://github.com/PolicyEngine/us-hank-model"
        ) from e
    return us_hank, model, one_asset, distributional


def _hank_module(variant: str):
    _, model, one_asset, _ = _import_us_hank()
    return {"two_asset": model, "one_asset": one_asset}[variant]


def _hank_solved(variant: str, T: int = HANK_T):
    """(steady state, GE jacobian) for a variant, cached at module level."""
    key = (variant, int(T))
    if key in _HANK_CACHE:
        return _HANK_CACHE[key]
    mod = _hank_module(variant)
    ss = mod.solve_steady_state()
    G = mod.solve_jacobian(ss, T=int(T))
    _HANK_CACHE[key] = (ss, G)
    return ss, G


def _hank_check_kind(kind: str, variant: str) -> None:
    if variant not in HANK_VARIANTS:
        raise ValueError(
            f"variant must be one of {HANK_VARIANTS}, got {variant!r}. "
            "'two_asset' is the Auclert-Bardóczy-Rognlie-Straub (2021) paper "
            "model; 'one_asset' is a fast no-capital variant (monetary and "
            "productivity shocks only)."
        )
    entry = _HANK_KIND_INDEX.get(kind)
    if entry is None:
        known = ", ".join(sorted(_HANK_KIND_INDEX))
        raise ValueError(
            f"kind must be one of: {known}; got {kind!r}. There is "
            "deliberately no transfer or tax-rate shock: the model's labor "
            "tax is endogenous (the fiscal block balances the budget), so no "
            "such exogenous instrument exists in the DAG — inventing one "
            "would produce plausible-looking wrong numbers."
        )
    if variant not in entry["variants"]:
        raise ValueError(
            f"kind {kind!r} is not available in the {variant!r} variant "
            f"(available there: monetary, productivity). The one-asset DAG "
            "has no exogenous G — use variant='two_asset' for fiscal shocks."
        )


def hank_list_shocks() -> list[dict]:
    """Shockable HANK instruments with descriptions, units and variants."""
    return [dict(k) for k in HANK_SHOCK_KINDS]


# Monetary: us_hank.REFERENCE_MONETARY_PERSISTENCE, the value in the authors'
# one-asset notebook; an easing then lowers the policy rate in two_asset. It
# was 0.9 until 24 Dec 2026, where an easing raises it. fiscal_spending is
# absent on purpose: see _hank_persistence.
HANK_DEFAULT_PERSISTENCE = {"monetary": 0.61, "productivity": 0.9}


def _hank_persistence(kind: str, persistence: float | None) -> float:
    """Resolve the AR(1) persistence of a HANK shock.

    ``fiscal_spending`` has no default (decision on us-hank-model #5): the
    impact multiplier is 0.175 at persistence 0.8 and 0.075 at 0.9 (linear;
    the nonlinear model gives 0.251 at 0.8, and one doubling of the household
    grids moves the 0.175 by 5.9%), and the 20-quarter cumulative multiplier is negative at both, so a silent default
    would pick the answer to "what is the multiplier". The other kinds keep
    ``HANK_DEFAULT_PERSISTENCE``.
    """
    if persistence is None:
        if kind == "fiscal_spending":
            raise ValueError(
                "persistence is required for kind='fiscal_spending': the "
                "spending multiplier depends on it (impact multiplier 0.175 "
                "at persistence=0.8, 0.075 at persistence=0.9; the nonlinear "
                "model gives 0.251 at 0.8), so there is "
                "no default. Pass persistence in [0, 1) and quote it with "
                "any multiplier."
            )
        return HANK_DEFAULT_PERSISTENCE[kind]
    return float(persistence)


def hank_shock(
    kind: str,
    size: float,
    persistence: float | None = None,
    horizon: int = HANK_DEFAULT_HORIZON,
    variant: str = "two_asset",
    include_distribution: bool = False,
    name: str | None = None,
) -> dict:
    """Run one stylized HANK shock experiment and return the IRFs.

    The HANK analogue of frbus_shock: a raw shock in model units, no
    PolicyEngine reform translation (there is deliberately no such bridge —
    the model scores stylized shocks, not detailed tax reforms). The shock is
    an AR(1) path ``size * persistence**t``; responses are LINEAR (first-order
    sequence-space) deviations around the calibrated steady state, so they
    scale exactly with ``size`` and carry no state-dependence.

    ``include_distribution`` (two_asset only) adds steady-state MPC statistics
    and the impact consumption response by total-wealth quartile — a
    first-order approximation from steady-state policies, capturing the
    MPC-heterogeneity channel only, not full household-level dynamics.

    Alongside the package's Y/C/I/pi/r, the result surfaces the pre-tax
    real wage ``w`` and labor ``N`` IRFs (% deviations from steady state),
    computed from the same GE Jacobian — the inputs hank_shock_incidence
    builds its household-level overlay on.

    First call per variant pays the steady-state (~13s) + jacobian (~5s)
    solves; both are cached, so every later call is effectively instant.
    """
    _hank_check_kind(kind, variant)
    size = _finite("size", size)
    horizon = int(horizon)
    if not 1 <= horizon <= HANK_T:
        raise ValueError(f"horizon must be between 1 and {HANK_T}, got {horizon}")
    persistence = _hank_persistence(kind, persistence)
    if not 0.0 <= persistence < 1.0:
        raise ValueError(
            f"persistence must be in [0, 1) — the shock path is "
            f"size * persistence**t and must decay — got {persistence}"
        )
    if include_distribution and variant != "two_asset":
        raise ValueError(
            "include_distribution requires variant='two_asset': the one-asset "
            "variant has no illiquid asset, so the liquid/total-wealth "
            "distributional cuts are not defined for it."
        )

    mod = _hank_module(variant)
    ss, G = _hank_solved(variant)
    irf = mod.shock(kind, float(size), persistence, T=HANK_T, ss=ss, G_jac=G)

    # The package's shock() returns Y/C/I/pi/r only; surface the pre-tax
    # real wage w and labor N the same way it computes the others — from
    # the GE Jacobian and the exogenous path — as % deviations from steady
    # state. Both variants expose w and N (w is a solved unknown; N is a
    # block output); if an upstream change ever drops one, the series is
    # omitted rather than invented, and from_hank_result errors clearly.
    for extra in ("w", "N"):
        if extra not in irf:
            # Membership checks, not a broad try/except: a genuine
            # computation bug (shape mismatch, degenerate steady state) must
            # raise here, not surface later as a confusing "series missing".
            if (
                extra not in G
                or irf["shock_input"] not in G[extra]
                or extra not in ss
            ):
                continue
            if not float(ss[extra]):
                # Present but zero is a calibration anomaly, not an absent
                # series — surface it rather than masking it as "omitted".
                raise RuntimeError(
                    f"HANK steady state has {extra} == 0; refusing to "
                    "divide a wage/labor IRF by a degenerate steady state — "
                    "inspect the calibration"
                )
            irf[extra] = (
                100.0 * (G[extra][irf["shock_input"]] @ irf["shock"])
                / float(ss[extra])
            )

    # The nominal policy rate, from the same GE Jacobian. It is a rate, so a
    # pp deviation (x100), not a % deviation from its steady state. Omitted,
    # never invented, when the variant's Jacobian does not carry it.
    if "i" not in irf and "i" in G and irf["shock_input"] in G["i"]:
        irf["i"] = 100.0 * (G["i"][irf["shock_input"]] @ irf["shock"])

    series_names = [v for v in HANK_HEADLINE if v in irf]
    series = {
        v: [round(float(x), 6) for x in irf[v][:horizon]] for v in series_names
    }
    shock_path = [round(float(x), 8) for x in irf["shock"][:horizon]]
    rows = [
        {"quarter": t, **{v: series[v][t] for v in series_names},
         "shock": shock_path[t]}
        for t in range(horizon)
    ]

    def _peak(values):
        best = max(range(len(values)), key=lambda i: abs(values[i]))
        return {"value": values[best], "quarter": best}

    peaks = {v: _peak(series[v]) for v in series_names}

    entry = _HANK_KIND_INDEX[kind]
    result = {
        "name": name or f"{kind} shock {size:+g} (persistence {persistence:g})",
        "provenance": _provenance(
            model_id="us-hank",
            distribution="us-hank-model",
            data_vintage="Auclert-Bardóczy-Rognlie-Straub (2021) calibration",
            baseline="calibrated steady state (production grids)",
        ),
        "kind": kind,
        "shock_input": irf["shock_input"],
        "size": float(size),
        "units": entry["units"],
        "persistence": persistence,
        "horizon": horizon,
        "variant": variant,
        "framing": (
            "Partial replication of Auclert, Bardóczy, Rognlie & Straub "
            "(Econometrica 2021): six of seven solved steady-state parameters "
            "match the paper; shock signs are tested; one published magnitude "
            "(impact consumption after a monetary shock) is matched within "
            "about 2%, the other magnitudes are not validated; "
            "stylized shocks around a calibrated steady state; NOT a "
            "forecaster and does not score detailed tax reforms; responses "
            "are linear/first-order."
        ),
        "series_meaning": {v: HANK_HEADLINE[v] for v in series_names},
        "results": rows,
        "peaks": peaks,
    }

    # Same misuse guard as frbus_shock: a converged run in which nothing moves
    # is a mis-specified experiment (e.g. size=0), not a finding.
    if all(abs(peaks[v]["value"]) < 1e-12 for v in series_names):
        result["warning"] = (
            f"every response is numerically zero: the {size:+g} {kind} shock "
            "did not move the model. Treat this as a mis-specified experiment "
            "(check the size and its units in hank_summary), not as evidence "
            "of no effect."
        )

    if include_distribution:
        _, _, _, distributional = _import_us_hank()
        stats = distributional.summary(ss)
        result["distributional"] = {
            "note": (
                "FIRST-ORDER APPROXIMATION from steady-state policies: the "
                "by-quantile impact consumption response allocates the "
                "aggregate response in proportion to each group's liquid-asset "
                "MPC. It captures the MPC-heterogeneity channel, not full "
                "household-level dynamics."
            ),
            "aggregate_quarterly_mpc_liquid": round(
                float(stats["aggregate_quarterly_mpc_liquid"]), 4
            ),
            "mpc_by_liquid_quartile": {
                k: round(float(v), 4)
                for k, v in stats["mpc_by_liquid_quartile"].items()
            },
            # An MPC means nothing without the windfall it was measured
            # out of (us-hank-model: "Quote the number with its windfall
            # size, or not at all"), so the convention ships with it.
            "mpc_windfall": _hank_mpc_windfall(stats),
            "hand_to_mouth_share": round(
                float(stats["hand_to_mouth_share"]), 4
            ),
            **_hank_high_mpc_share(stats),
            "hand_to_mouth_definition": {
                "liquid_threshold_model_units": round(
                    float(stats["hand_to_mouth_breakdown"]["threshold"]), 4
                ),
                "constrained_share_at_zero_liquid": round(
                    float(stats["hand_to_mouth_breakdown"]["constrained_share"]), 4
                ),
                "note": (
                    "Share with liquid assets below the threshold (model units, "
                    "steady-state quarterly output = 1). Most of it is the atom "
                    "of households holding exactly zero liquid assets "
                    "(constrained_share_at_zero_liquid), so the count barely "
                    "depends on the threshold."
                ),
            },
            "impact_consumption_response_pct_by_wealth_quartile": {
                k: round(float(v), 4)
                for k, v in distributional.consumption_response_by_wealth_quantile(
                    ss, irf
                ).items()
            },
        }
    return result


# us-hank-model docs/DISTRIBUTIONAL.md maps model units to dollars at 2025 US GDP per
# household, about $58,000 a quarter (steady-state quarterly output Y = 1).
HANK_USD_PER_MODEL_UNIT_PER_HOUSEHOLD = 58_000


def _hank_high_mpc_share(stats: dict) -> dict:
    """The model's high-MPC share with the windfall it was measured out of.

    hand_to_mouth_share counts households by liquid wealth (about 54%); most
    of them hold illiquid wealth and spend little of a rebate. us-hank-model
    #17 added the behavioural count: the share with an MPC above a threshold.
    It is passed through as the model reports it, at the model's default
    windfall, and omitted for a model build that predates it.
    """
    block = stats.get("high_mpc_share")
    if not isinstance(block, dict) or "share" not in block:
        return {}
    return {
        "high_mpc_share": {
            "share": round(float(block["share"]), 4),
            "mpc_threshold": float(block["mpc_threshold"]),
            "windfall_frac_of_quarterly_income": float(
                block["windfall_frac_of_quarterly_income"]
            ),
            "note": (
                "Share of households with an MPC above the threshold out of "
                "a windfall of this fraction of mean quarterly labour "
                "income. The share falls as the windfall grows: on the "
                "model's refined grid it is about 3% at $1,000 "
                "(us-hank-model tests/test_refined_mpc.py). Read it beside "
                "hand_to_mouth_share, which counts by liquid wealth, not by "
                "spending behaviour."
            ),
        }
    }


def _hank_mpc_windfall(stats: dict) -> dict:
    """The windfall convention behind the reported MPCs, in words and dollars."""
    frac = stats.get("mpc_windfall_frac_of_quarterly_income")
    units = stats.get("mpc_windfall_model_units")
    usd = (
        None if units is None
        else int(round(units * HANK_USD_PER_MODEL_UNIT_PER_HOUSEHOLD, -2))
    )
    return {
        "frac_of_mean_quarterly_post_tax_labour_income": frac,
        "model_units": None if units is None else round(float(units), 4),
        "approx_usd_per_household": usd,
        "note": (
            "MPCs are measured out of this windfall. It is far larger than "
            "the 2001 and 2008 US tax rebates ($300-900) that the empirical "
            "MPC range of roughly 0.15-0.25 comes from, and the model's MPC "
            "falls with windfall size, so do not compare it with that range. "
            "Dollar figure: model units x about $58,000 (2025 US GDP per "
            "household per quarter), as in us-hank-model docs/DISTRIBUTIONAL.md."
        ),
    }


def hank_summary() -> dict:
    """Static metadata and validation provenance for the US HANK member.

    No solve: instant, like frbus_summary. States what the model is, the
    available shock kinds and variants, and the honest scope limits.
    """
    out = {
        "model": "US two-asset HANK (sequence-space)",
        "implementation": "us_hank — PolicyEngine/us-hank-model, built on the "
                          "authors' sequence-jacobian toolkit at the paper's "
                          "production grids (nB=50, nA=70, nK=50)",
        "upstream": "Auclert, Bardóczy, Rognlie & Straub, 'Using the "
                    "Sequence-Space Jacobian to Solve and Estimate "
                    "Heterogeneous-Agent Models', Econometrica 2021",
        "package_version": _package_version("us-hank-model"),
        "framing": (
            "Partial replication: six of seven solved steady-state parameters "
            "match; one published IRF magnitude (impact consumption after a "
            "monetary shock) is matched within about 2%, the other IRF "
            "magnitudes are not validated; stylized shocks; not a "
            "forecaster; distributional outputs are "
            "first-order: steady-state MPCs and an MPC-proportional split of "
            "the aggregate response."
        ),
        "variants": {
            "two_asset": "the paper model: liquid + illiquid assets, sticky "
                         "prices and wages, capital; all three shock kinds",
            "one_asset": "fast textbook variant: no capital (no investment "
                         "IRF), no exogenous G; monetary and productivity "
                         "shocks only",
        },
        "shock_kinds": hank_list_shocks(),
        "no_tax_or_transfer_instrument": (
            "The labor tax rate is endogenous — the fiscal block balances the "
            "government budget (tax = (r*Bg + G)/(w*N)) — so a fiscal_spending "
            "shock is implicitly tax-financed and there is NO transfer or "
            "tax-rate shock kind."
        ),
        "solution_method": "first-order (linear) impulse responses via the "
                           "general-equilibrium sequence-space Jacobian "
                           f"(T={HANK_T}); responses scale exactly with the "
                           "shock size. The model itself is not linear at "
                           "the sizes users run: for a 1%-of-GDP spending "
                           "rise (persistence 0.8) its nonlinear transition "
                           "gives an impact multiplier of about 0.25 against "
                           "the linear 0.175, and a cut of the same size "
                           "about 0.125",
        "runtime": "steady state ~13s and jacobian ~5s on first use per "
                   "variant, both cached in-process; IRFs are then instant",
        "validation": {
            "suite": "the model repo's replication suite gates the six "
                     "steady-state parameters that match the paper's Table "
                     "B.III, market clearing, shock-response signs, and "
                     "one published magnitude (impact consumption after a "
                     "monetary shock, Fig. 7a, within about 2%, units "
                     "inferred); the other IRF magnitudes are regression "
                     "pins on this implementation, not checks against the "
                     "paper",
            "note": "a replication gate, not a forecast-accuracy claim: no "
                    "predictive validation exists or is claimed for this model",
        },
        "reform_bridge": (
            "NONE. There is deliberately no PolicyEngine-reform bridge for "
            "the HANK member: it scores stylized aggregate shocks, not "
            "detailed tax reforms, and no mapping exists from a PolicyEngine "
            "US reform to its three exogenous instruments. score_reform "
            "rejects model='hank'; hank_shock is the supported entry point."
        ),
    }
    out["provenance"] = _provenance(
        model_id="us-hank",
        distribution="us-hank-model",
        data_vintage="Auclert-Bardóczy-Rognlie-Straub (2021) calibration",
        baseline="calibrated steady state (production grids)",
    )
    return out


# ---------------------------------------------------------------------------
# UK SVAR adapters
# ---------------------------------------------------------------------------

# In-process caches. Estimation + identification is the slow part; keyed by
# draws. Forecast results keyed by (horizons, draws).
_ESTIMATION_CACHE: dict[int, dict] = {}
_FORECAST_CACHE: dict[tuple[int, int], dict] = {}
_SHOCKS_CACHE: dict[int, dict] = {}


def _covid_dummies(index) -> np.ndarray:
    import pandas as pd

    quarters = pd.period_range("2020Q1", "2021Q2", freq="Q")
    D = np.zeros((len(index), len(quarters)))
    for j, q in enumerate(quarters):
        D[:, j] = (index == q).astype(float)
    return D


# Estimation window for the hosted SVAR (start of Great-Moderation sample;
# end held fixed so hosted results only move on a deliberate refresh). The
# provenance strings are derived from the actual df_est index, never retyped.
#
# 2026-07-24 refresh: bumped 2023Q2 -> 2025Q1 (126 -> 133 observations) to match
# the sample boe-var-model's production replication now runs on. Held one
# quarter short of the 2026Q1 data edge, matching the repo, so the forecast
# origin sits outside the estimation sample.
#
# 2026-12-28 refresh: 2025Q1 -> 2025Q3 (133 -> 135 observations), four quarters
# before the 2026Q3 data edge, as in boe-var-model #65.
_SVAR_EST_START = "1992Q1"
_SVAR_EST_END = "2025Q3"

# Default posterior draws for hosted calls. Re-measured on the 1992Q1-2025Q1
# estimation sample with the 2026Q2 dataset pinned since #233 (seed 0, six
# Covid dummies): draws=500 -> 34 accepted, ESS 15.0; 1000 -> 80, ESS 40.6;
# 2000 -> 159, ESS 48.7; 3500 -> 264, ESS 91.5; 6000 -> 455, ESS 181.4 (the
# hosted round of 12 Nov 2026). The 2026Q1 dataset gave 135 / ESS 65.3 at
# 2000. Re-measured again at boe_var 17f5d82 (world CPI seasonally adjusted,
# boe-var-model #34; 21 Nov 2026): 500 -> 31, ESS 14.6; 1000 -> 67, ESS 21.7;
# 2000 -> 147, ESS 55.3; 3500 -> 260, ESS 106.1; 6000 -> 430, ESS 185.6.
# With the importance weights corrected (boe_var 93d4a93, 24 Dec 2026) the
# same draws are accepted and ESS falls a little: 500 -> 11.7; 1000 -> 23.6;
# 2000 -> 54.1; 3500 -> 97.4; 4000 -> 300 accepted, ESS 117.2; 6000 -> 166.8.
# boe_var 0398056 (boe-var-model #50, #51) computes the same weights about 30
# times faster, so the default moved from 2000 to 10000 on 24 Dec 2026: 702
# accepted, ESS 270.5, above the ~200 that repository advises for 90% bands.
# At boe_var f7c4339 (world CPI on full quarters, boe-var-model #49; same day):
# 500 -> 29, ESS 10.8; 1000 -> 68, ESS 23.5; 2000 -> 136, ESS 43.3; 3500 ->
# 249, ESS 90.6; 4000 -> 286, ESS 104.2; 6000 -> 420, ESS 162.9; 10000 -> 696,
# ESS 264.8.
# With the lag decay of the prior corrected (boe-var-model #57, 25 Dec 2026):
# 500 -> 27, ESS 10.6; 1000 -> 51, ESS 21.9; 2000 -> 120, ESS 60.4; 3500 ->
# 217, ESS 97.7; 4000 -> 250, ESS 111.6; 6000 -> 368, ESS 168.9; 10000 -> 580,
# ESS 227.6.
# On data through 2026Q3, estimated to 2025Q3 (boe-var-model #65, 28 Dec 2026):
# 500 -> 35, ESS 12.1; 1000 -> 63, ESS 19.5; 2000 -> 137, ESS 41.2; 3500 ->
# 254, ESS 87.0; 4000 -> 291, ESS 105.5; 6000 -> 412, ESS 149.0; 10000 -> 665,
# ESS 258.7 ("by_draws" in papers/boe-svar/figures/draw_count_comparison.json).
# The whole estimate takes about 5 seconds locally and on a GitHub runner; a
# cold hosted call is not timed yet. This constant is the only place the
# default is set: the MCP tools and the CLI read it. A run whose ESS is below
# 100 gets a `warnings` entry that points back to the default.
_SVAR_DEFAULT_DRAWS = 10_000
_SVAR_MIN_DRAWS = 50
_SVAR_MAX_DRAWS = 10_000
_SVAR_MIN_HORIZONS = 1
_SVAR_MAX_HORIZONS = 40
_OBR_MIN_PERIODS = 1
# The OBR databank runs 2025Q1..2031Q1 (obr_macro/baseline.py START, END),
# so a shock applied from 2025Q1 fits at most 25 quarters. run_reform solves
# and reports only start..end; before 6 Nov 2026 obr_shock never passed
# ``end``, so every run stopped at run_reform's 2027Q4 default and a
# periods=20 request summed 12 quarters into a "20-quarter" cumulative.
_OBR_START = "2025Q1"
_OBR_DEFAULT_END = "2027Q4"
_OBR_DATA_END = "2031Q1"
_OBR_MAX_PERIODS = 25


def _obr_window_end(periods: int) -> str:
    """Last quarter to solve so every shocked quarter is in the results.

    Never earlier than run_reform's own 2027Q4 default, so short shocks
    keep their post-shock quarters (the reversion is part of the answer),
    and never past the databank's last quarter.
    """
    import pandas as pd

    last_shocked = pd.Period(_OBR_START, freq="Q") + (int(periods) - 1)
    end = max(last_shocked, pd.Period(_OBR_DEFAULT_END, freq="Q"))
    if end > pd.Period(_OBR_DATA_END, freq="Q"):
        raise ValueError(
            f"periods={periods} runs past the OBR databank's last quarter "
            f"{_OBR_DATA_END}; at most {_OBR_MAX_PERIODS} quarters from "
            f"{_OBR_START}"
        )
    return str(end)


def _bounded_int(name: str, value: int, minimum: int, maximum: int) -> int:
    """Normalize a public integer input and reject unsafe work requests."""
    try:
        normalized = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if normalized != value:
        raise ValueError(f"{name} must be an integer")
    if not minimum <= normalized <= maximum:
        raise ValueError(
            f"{name} must be between {minimum} and {maximum}; got {value}"
        )
    return normalized


def _finite(name: str, value) -> float:
    """A shock size as a finite float; NaN/inf would solve to NaN paths."""
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number, got {value!r}") from exc
    if not np.isfinite(out):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return out


def _estimate(draws: int = _SVAR_DEFAULT_DRAWS, seed: int = 0) -> dict:
    """Estimate the BVAR and identify structural shocks. Cached by draws."""
    if draws in _ESTIMATION_CACHE:
        return _ESTIMATION_CACHE[draws]
    analysis, forecast, BVAR, load_data, identify, ess = _import_boe_var()
    import pandas as pd

    rng = np.random.default_rng(seed)
    df_full = load_data()
    df_full = df_full.loc[df_full.index >= pd.Period(_SVAR_EST_START, "Q")]
    df_est = df_full.loc[df_full.index <= pd.Period(_SVAR_EST_END, "Q")]
    dummies_est = _covid_dummies(df_est.index)
    dummies_full = _covid_dummies(df_full.index)

    model = BVAR(df_est.to_numpy(dtype=float), lags=4, dummies=dummies_est)
    posterior = model.sample_posterior(draws, seed=seed)
    triples = identify(posterior, rng=rng)
    if not triples:
        raise RuntimeError(
            f"No accepted identified draws out of {draws}; raise draws."
        )
    pairs = [(d, B) for d, B, _ in triples]
    w = np.array([t[2] for t in triples], dtype=float)
    try:
        from boe_var.identification import weak_inference_warnings
        warnings = weak_inference_warnings(len(pairs), float(ess(w)), draws)
    except ImportError:  # older boe_var without the helper
        warnings = []
        if len(pairs) < 100 or float(ess(w)) < 100.0:
            warnings.append(
                f"Weak inference: {len(pairs)} accepted draws, "
                f"importance-weight ESS {float(ess(w)):.1f} (thresholds "
                "100/100); bands may be noisy. Re-run with a higher draw "
                "count."
            )
    # boe_var suggests a draw count with 50% headroom, which can be above the
    # most this tool runs. Point to the default instead, the one piece of
    # advice the tool text gives.
    advice = (
        f" Re-run with the default of {_SVAR_DEFAULT_DRAWS:,} draws."
        if draws < _SVAR_DEFAULT_DRAWS else ""
    )
    warnings = [
        re.sub(r" Re-run with (?:draws >= \d+|a higher draw count)\.$", "", msg)
        + advice
        for msg in warnings
    ]
    out = {
        "df_full": df_full,
        "y_full": df_full.to_numpy(dtype=float),
        "dummies_full": dummies_full,
        "pairs": pairs,
        "weights": w,
        "n_accepted": len(pairs),
        "n_draws": draws,
        "ess": float(ess(w)),
        "estimation_sample": f"{df_est.index[0]}-{df_est.index[-1]}",
        "warnings": warnings,
        "rng": rng,
        "modules": (analysis, forecast),
    }
    _ESTIMATION_CACHE[draws] = out
    return out


def svar_forecast(horizons: int = 12,
                  draws: int = _SVAR_DEFAULT_DRAWS) -> dict:
    """YoY UK GDP growth and CPI inflation forecast from the UK SVAR.

    Returns median and 68/90 percent bands per future quarter. Bands combine
    parameter and shock uncertainty. Cached in-process by (horizons, draws).
    """
    horizons = _bounded_int(
        "horizons", horizons, _SVAR_MIN_HORIZONS, _SVAR_MAX_HORIZONS
    )
    draws = _bounded_int("draws", draws, _SVAR_MIN_DRAWS, _SVAR_MAX_DRAWS)
    key = (horizons, draws)
    if key in _FORECAST_CACHE:
        return _FORECAST_CACHE[key]
    est = _estimate(draws)
    analysis, forecast = est["modules"]
    y_full = est["y_full"]
    rng = np.random.default_rng(1)

    tail = y_full[-4:]  # last 4 actual levels for the YoY transform
    yoy_paths, pw = [], []
    n_paths = 5
    for i, (d, _B) in enumerate(est["pairs"]):
        for _ in range(n_paths):
            # Every path is drawn for the longest horizon and then cut. The
            # paths share one random stream, so drawing only the horizon asked
            # for gave each path different shocks at each horizon, and a
            # quarter's figure changed with the number of quarters requested.
            path = forecast.sample_forecast(
                d, y_full, horizons=_SVAR_MAX_HORIZONS, rng=rng
            )[:horizons]
            yoy_paths.append(forecast.yoy(np.vstack([tail, path])))
            pw.append(est["weights"][i])
    bands = analysis.aggregate(yoy_paths, weights=np.asarray(pw))
    # forecast.yoy is the four-quarter LOG difference; ONS, the BoE MPR and
    # the OBR EFO publish the simple rate 100*(P_t/P_{t-4}-1), which is
    # higher by ~x^2/200 (issue #208). The map is monotone, so converting
    # the aggregated median and band edges equals the bands of converted
    # paths. Prefer boe_var's helper (boe-var-model#18); fall back to the
    # same formula on older builds.
    to_simple = getattr(
        forecast, "log_to_simple_pct",
        lambda x: 100.0 * np.expm1(np.asarray(x, dtype=float) / 100.0),
    )
    bands = {
        k: (to_simple(v) if k in ("median", "lo68", "hi68", "lo90", "hi90")
            else v)
        for k, v in bands.items()
    }

    last_q = est["df_full"].index[-1]
    quarters = [str(last_q + h) for h in range(1, horizons + 1)]

    def _series(idx: int) -> list[dict]:
        return [
            {
                "quarter": quarters[h],
                "median": round(float(bands["median"][h, idx]), 3),
                "lo68": round(float(bands["lo68"][h, idx]), 3),
                "hi68": round(float(bands["hi68"][h, idx]), 3),
                "lo90": round(float(bands["lo90"][h, idx]), 3),
                "hi90": round(float(bands["hi90"][h, idx]), 3),
            }
            for h in range(horizons)
        ]

    out = {
        "model": "UK SVAR (BVAR, sign-identified)",
        "provenance": _provenance(
            model_id="boe-svar",
            distribution="boe_var",
            data_vintage=f"conditioned through {last_q}",
            baseline=f"unconditional forecast from {last_q}",
            estimation_sample=est["estimation_sample"],
        ),
        "forecast_origin": str(last_q),
        "horizons": horizons,
        "draws": draws,
        "accepted_draws": est["n_accepted"],
        "ess": round(est["ess"], 1),
        "warnings": list(est["warnings"]),
        "units": "YoY percent, simple four-quarter rate "
                 "100*(P_t/P_{t-4}-1), the basis ONS, the BoE and the OBR "
                 "publish (converted from the model's log difference)",
        "gdp_growth_yoy": _series(list(est["df_full"].columns).index(_COL_GDP)),
        "cpi_inflation_yoy": _series(list(est["df_full"].columns).index(_COL_CPI)),
    }
    _FORECAST_CACHE[key] = out
    return out


def _shock_reading(name: str, p: float, quarter: str, weak: bool) -> str:
    """One sentence on a shock's sign. With a weak identification sample
    (fewer than 100 accepted draws or an ESS under 100) the payload already
    warns that its quantiles are unreliable, so the reading must not say
    "clearly": it says at most "probably" and ends by saying it is indicative."""
    p_dom = max(p, 1 - p)
    sign = "positive" if p >= 0.5 else "negative"
    conf = "clearly" if p_dom >= 0.8 else ("probably" if p_dom >= 0.65 else "ambiguously")
    if weak and conf == "clearly":
        conf = "probably"
    reading = (f"{name} shock was {conf} {sign} in {quarter} "
               f"(P({'+' if p >= 0.5 else '−'}) = {p_dom:.2f}).")
    if weak:
        reading += " Indicative only: weak identification sample."
    return reading


def svar_latest_shocks(draws: int = _SVAR_DEFAULT_DRAWS) -> dict:
    """P(sign) of the 6 identified structural shocks in the latest data quarter."""
    key = _bounded_int("draws", draws, _SVAR_MIN_DRAWS, _SVAR_MAX_DRAWS)
    if key in _SHOCKS_CACHE:
        return _SHOCKS_CACHE[key]
    est = _estimate(key)
    analysis, forecast = est["modules"]
    from boe_var.analysis import SHOCK_NAMES

    y_full, dummies_full = est["y_full"], est["dummies_full"]

    resid_cache: dict[int, np.ndarray] = {}

    def resid_fn(draw):
        k = id(draw)
        if k not in resid_cache:
            resid_cache[k] = forecast.reduced_form_residuals(draw, y_full, dummies_full)
        return resid_cache[k]

    dist = forecast.shock_distribution_T(est["pairs"], resid_fn, weights=est["weights"])
    last_q = str(est["df_full"].index[-1])

    # Canonical upstream schema (boe_var's own index lists), not a label
    # heuristic; the contract test asserts SHOCK_NAMES stays aligned with it.
    from boe_var.analysis import UK_SHOCKS, WORLD_SHOCKS

    identified = sorted(WORLD_SHOCKS + UK_SHOCKS)

    weak = est["n_accepted"] < 100 or est["ess"] < 100
    shocks = []
    for j in identified:
        p = float(dist["p_pos"][j])
        shocks.append(
            {
                "shock": SHOCK_NAMES[j],
                "p_positive": round(p, 3),
                "p_negative": round(1 - p, 3),
                "reading": _shock_reading(SHOCK_NAMES[j], p, last_q, weak),
            }
        )
    out = {
        "quarter": last_q,
        "provenance": _provenance(
            model_id="boe-svar",
            distribution="boe_var",
            data_vintage=f"conditioned through {last_q}",
            baseline="identified structural shocks",
            estimation_sample=est["estimation_sample"],
        ),
        "draws": key,
        "accepted_draws": est["n_accepted"],
        "ess": round(est["ess"], 1),
        "warnings": list(est["warnings"]),
        "shocks": shocks,
    }
    _SHOCKS_CACHE[key] = out
    return out


# ---------------------------------------------------------------------------
# PolicyEngine microsimulation adapters (household calculator)
# ---------------------------------------------------------------------------
#
# policyengine imports its full UK+US country models on first import (~20s),
# so it is imported lazily inside the adapters, never at module level.
# Population-level scoring lives in pe_population_impact below; UK data
# requires a HUGGING_FACE_TOKEN for the first download.

def _import_pe():
    try:
        import policyengine as pe
    except ImportError as e:
        raise ImportError(
            "The `policyengine` package is not importable. "
            "Install it with: pip install policyengine"
        ) from e
    return pe


# Curated well-known reform parameters. Every path below has been verified to
# resolve through a calculate_household(reform=...) run.
PE_PARAMETERS = [
    {
        "country": "uk",
        "path": "gov.hmrc.income_tax.rates.uk[0].rate",
        "description": "Income tax basic rate (England/Wales/NI)",
        "unit": "decimal rate",
    },
    {
        "country": "uk",
        "path": "gov.hmrc.income_tax.rates.uk[1].rate",
        "description": "Income tax higher rate",
        "unit": "decimal rate",
    },
    {
        "country": "uk",
        "path": "gov.hmrc.income_tax.allowances.personal_allowance.amount",
        "description": "Income tax personal allowance",
        "unit": "GBP per year",
    },
    {
        "country": "uk",
        "path": "gov.dwp.universal_credit.means_test.reduction_rate",
        "description": "Universal Credit taper (earnings reduction) rate",
        "unit": "decimal rate",
    },
    {
        "country": "uk",
        "path": "gov.hmrc.national_insurance.class_1.rates.employee.main",
        "description": "Employee National Insurance main rate",
        "unit": "decimal rate",
    },
    {
        "country": "uk",
        "path": "gov.hmrc.child_benefit.amount.eldest",
        "description": "Child Benefit weekly amount for the eldest child",
        "unit": "GBP per week",
    },
    {
        "country": "uk",
        "path": "gov.hmrc.cgt.basic_rate",
        "description": "Capital gains tax rate for basic-rate taxpayers",
        "unit": "decimal rate",
        "note": "valid reform path, but calculate_household does not compute CGT: household results will not move. Use with population_reform_impact / pe_population_impact.",
    },
    {
        "country": "uk",
        "path": "gov.hmrc.cgt.higher_rate",
        "description": "Capital gains tax rate for higher/additional-rate taxpayers",
        "unit": "decimal rate",
        "note": "valid reform path, but calculate_household does not compute CGT: household results will not move. Use with population_reform_impact / pe_population_impact.",
    },
    {
        "country": "uk",
        "path": "gov.hmrc.cgt.annual_exempt_amount",
        "description": "Capital gains tax annual exempt amount",
        "unit": "GBP per year",
        "note": "valid reform path, but calculate_household does not compute CGT: household results will not move. Use with population_reform_impact / pe_population_impact.",
    },
    {
        "country": "us",
        "path": "gov.irs.credits.ctc.amount.base[0].amount",
        "description": "Child Tax Credit base amount per child",
        "unit": "USD per year",
    },
    {
        "country": "us",
        "path": "gov.irs.credits.ctc.amount.adult_dependent",
        "description": "CTC amount for adult dependents (credit for other dependents)",
        "unit": "USD per year",
    },
    {
        "country": "us",
        "path": "gov.irs.income.bracket.rates.2",
        "description": "Federal income tax rate (bracket 2 — the 12% bracket)",
        "unit": "decimal rate",
    },
    {
        "country": "us",
        "path": "gov.irs.deductions.standard.amount.JOINT",
        "description": "Standard deduction for joint filers",
        "unit": "USD per year",
    },
]


def _pe_current_value(param):
    """The parameter value in force today, from upstream's own value history.

    The value with the latest start_date that is <= today. end_date is
    deliberately ignored: upstream builds parameter_values from a
    newest-first values_list, so each entry's end_date is the chronologically
    *previous* instant, not a validity end. "Today" is the server's local
    date (date.today()): around midnight a UK/US effective-date boundary can
    differ by a few hours — acceptable for listing metadata.
    """
    from datetime import date

    return _pe_value_at(param, date.today())


def _pe_value_at(param, on_date):
    """The parameter value in force on ``on_date`` (same rules as
    _pe_current_value: latest start_date <= on_date, end_date ignored)."""

    def _d(v):
        return v.date() if hasattr(v, "date") else v

    best_start, current = None, None
    for pv in param.parameter_values:
        start = _d(pv.start_date) if pv.start_date else None
        if start is not None and start <= on_date and (
            best_start is None or start > best_start
        ):
            best_start, current = start, pv.value
    return current


def pe_list_common_parameters(resolve: bool = True) -> list[dict]:
    """Curated PolicyEngine reform parameters, enriched from the live model.

    The path list is curated here, but baseline values, labels, and units are
    resolved from the policyengine package's own parameter tree at call time,
    so they can never go stale. A path that no longer resolves upstream is
    returned with ``"live": False`` and an explicit ``"live_error"`` instead
    of a silently wrong entry. ``resolve=False`` skips the (heavy) policyengine
    import and returns just the static catalogue.
    """
    out = [dict(p) for p in PE_PARAMETERS]
    if not resolve:
        return out
    try:
        pe = _import_pe()
    except Exception as e:
        # policyengine missing or its import broken: return the static
        # catalogue rather than failing the whole listing, but say so.
        for p in out:
            p["live"] = False
            p["live_error"] = f"{type(e).__name__}: {e}"
        return out
    for p in out:
        try:
            # getattr can return None on a base-only policyengine install
            # (no country models), so the whole lookup is guarded, not just
            # the parameter resolution.
            model = getattr(pe, p["country"]).model
            param = model.get_parameter(p["path"])
        except Exception as e:
            p["live"] = False
            p["live_error"] = f"{type(e).__name__}: {e}"
            continue
        p["live"] = True
        if param.label:
            p["label"] = param.label
        if param.unit:
            p["upstream_unit"] = param.unit
        p["baseline_value"] = _pe_jsonify_exact(_pe_current_value(param))
    return out


def _pe_jsonify_exact(value):
    """numpy scalar -> python scalar, NO rounding: policy values are exact
    (the display-rounding _pe_jsonify below would turn NI 0.1325 into 0.13)."""
    if isinstance(value, np.generic):
        return value.item()
    return value


def _pe_jsonify(value):
    """numpy scalar -> python scalar; round floats for readability."""
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float):
        return round(value, 2)
    return value


def _pe_entity_dict(mapping) -> dict:
    return {k: _pe_jsonify(v) for k, v in mapping.items()}


# ---------------------------------------------------------------------------
# Reform-dict validation (shared by every tool that accepts a reform)
# ---------------------------------------------------------------------------
#
# PolicyEngine's compile_reform (policyengine.tax_benefit_models.common.reform)
# accepts exactly two shapes per parameter path:
#
#   {"gov.path": 0.21}                  -> applied from {year}-01-01
#   {"gov.path": {"2026-01-01": 0.21}}  -> applied from that effective date
#
# Each (date, value) pair becomes a ParameterValue with start_date parsed by
# datetime.strptime(key, "%Y-%m-%d") and end_date=None — i.e. values are
# OPEN-ENDED with no expiry. A "start.end" range key therefore fails in
# strptime ("unconverted data remains: .2029-12-31"), and there is no
# supported way to express an end date: silently dropping the end would score
# a permanent reform while the caller asked for a temporary one. So ranges are
# rejected up front with an explicit explanation rather than faked.

_REFORM_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_REFORM_RANGE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})[.:](\d{4}-\d{2}-\d{2})$")

_REFORM_SHAPES_HELP = (
    "Supported reform shapes (per parameter path):\n"
    '  - flat value:      {"gov.hmrc.income_tax.rates.uk[0].rate": 0.21}\n'
    "  - effective date:  "
    '{"gov.hmrc.income_tax.rates.uk[0].rate": {"2026-01-01": 0.21}}\n'
    "A flat value takes effect from 1 January of the simulation year; a dated "
    "value takes effect from that date. Values are open-ended (no end date). "
    "Call list_reform_parameters for verified parameter paths and units."
)


def _is_parameter_number(value) -> bool:
    """Whether value is a number or true/false; NaN and infinity are not."""
    return isinstance(value, int) or (
        isinstance(value, float) and math.isfinite(value)
    )


def validate_reform(reform, *, argument: str = "reform") -> dict:
    """Validate a reform dict and return it normalised to {path: {date: value}}.

    Raises ValueError with an actionable message naming the supported shapes
    for anything else, so callers never see a raw pydantic/strptime dump.
    """
    if reform is None or (isinstance(reform, dict) and not reform):
        raise ValueError(
            f"{argument} must be a non-empty {{parameter_path: value}} dict.\n"
            + _REFORM_SHAPES_HELP
        )
    if not isinstance(reform, dict):
        raise ValueError(
            f"{argument} must be a non-empty {{parameter_path: value}} "
            f"dict, got {type(reform).__name__}.\n"
            + _REFORM_SHAPES_HELP
        )

    normalised: dict[str, object] = {}
    for path, spec in reform.items():
        if not isinstance(path, str) or not path:
            raise ValueError(
                f"{argument} keys must be parameter-path strings, got "
                f"{path!r}.\n" + _REFORM_SHAPES_HELP
            )
        if not isinstance(spec, dict):
            if _is_parameter_number(spec):
                # Left as a scalar: PolicyEngine applies it from
                # {year}-01-01, which is the documented behaviour.
                normalised[path] = spec
                continue
            raise ValueError(
                f"{argument}['{path}'] must be a number or a "
                f"{{date: value}} dict, got {type(spec).__name__} "
                f"({spec!r}).\n" + _REFORM_SHAPES_HELP
            )
        if not spec:
            raise ValueError(
                f"{argument}['{path}'] is an empty dict; give it a value or a "
                "{date: value} mapping.\n" + _REFORM_SHAPES_HELP
            )
        dated: dict[str, object] = {}
        for key, value in spec.items():
            key = str(key)
            range_match = _REFORM_RANGE_RE.match(key)
            if range_match:
                start, end = range_match.groups()
                raise ValueError(
                    f"{argument}['{path}'] uses the date-range key '{key}', "
                    "which the PolicyEngine reform-dict API does "
                    "not support: a reform value is applied from an effective "
                    "date and stays in force indefinitely (end_date is always "
                    f"None), so the end date {end} cannot be expressed.\n"
                    f"Use the start date alone to score the reform as "
                    f'permanent: {{"{start}": {value!r}}}. To approximate a '
                    "time-limited reform, score the affected years "
                    "individually (e.g. one population_reform_impact call per "
                    "year in the window) and treat later years as baseline.\n"
                    + _REFORM_SHAPES_HELP
                )
            if not _REFORM_DATE_RE.match(key):
                raise ValueError(
                    f"{argument}['{path}'] has the invalid date key '{key}'. "
                    "Effective dates must be YYYY-MM-DD.\n"
                    + _REFORM_SHAPES_HELP
                )
            if not _is_parameter_number(value):
                raise ValueError(
                    f"{argument}['{path}']['{key}'] must be a number, got "
                    f"{type(value).__name__} ({value!r}).\n"
                    + _REFORM_SHAPES_HELP
                )
            dated[key] = value
        normalised[path] = dated
    return normalised


def _validate_country(country, *, argument: str = "country") -> str:
    """Validate the country argument with an actionable message.

    Deliberately has NO default: 'uk' and 'us' are different tax-benefit
    models, and defaulting would silently score the wrong country for a US
    household. pe_population_impact keeps its historical country='uk' default
    for backwards compatibility; the household tools require it explicitly.
    """
    if country is None or country == "":
        raise ValueError(
            f"{argument} is required and must be 'uk' or 'us' — there is no "
            "default, because the two are different tax-benefit models and "
            "guessing would silently score the wrong country. Example: "
            'country="uk".'
        )
    if not isinstance(country, str):
        raise ValueError(
            f"{argument} must be the string 'uk' or 'us', got "
            f"{type(country).__name__} ({country!r})."
        )
    country = country.lower()
    if country not in ("uk", "us"):
        raise ValueError(f"{argument} must be 'uk' or 'us', got {country!r}")
    return country


def _validate_people(people, *, argument: str = "people") -> list[dict]:
    """Validate the people argument with an actionable message."""
    if not people:
        raise ValueError(
            f"{argument} is required: a non-empty list of person dicts with "
            "ANNUAL money amounts, e.g. "
            '[{"age": 35, "employment_income": 50000}, {"age": 5}].'
        )
    if not isinstance(people, list) or not all(
        isinstance(p, dict) for p in people
    ):
        raise ValueError(
            f"{argument} must be a list of person dicts, e.g. "
            '[{"age": 35, "employment_income": 50000}].'
        )
    return people


# Two-digit state FIPS codes, used to check that a county FIPS code lies in
# the household's state: policyengine-us takes the state from the state input
# and the county from county_fips independently, so a county without a state
# (or in another state) runs a California household in that county.
US_STATE_FIPS = {
    "AL": "01", "AK": "02", "AZ": "04", "AR": "05", "CA": "06", "CO": "08",
    "CT": "09", "DE": "10", "DC": "11", "FL": "12", "GA": "13", "HI": "15",
    "ID": "16", "IL": "17", "IN": "18", "IA": "19", "KS": "20", "KY": "21",
    "LA": "22", "ME": "23", "MD": "24", "MA": "25", "MI": "26", "MN": "27",
    "MS": "28", "MO": "29", "MT": "30", "NE": "31", "NV": "32", "NH": "33",
    "NJ": "34", "NM": "35", "NY": "36", "NC": "37", "ND": "38", "OH": "39",
    "OK": "40", "OR": "41", "PA": "42", "RI": "44", "SC": "45", "SD": "46",
    "TN": "47", "TX": "48", "UT": "49", "VT": "50", "VA": "51", "WA": "53",
    "WV": "54", "WI": "55", "WY": "56",
}
US_STATE_CODES = frozenset(US_STATE_FIPS)

# Household keys that set the state. policyengine.py documents `state_code`;
# `state_code_str` is the key this package documented before, and
# policyengine-us 2.x honours both.
US_STATE_KEYS = ("state_code", "state_code_str")

US_SPM_GEOGRAPHY_KINDS = ("county", "national", "metro")

_US_GEOGRAPHY_HELP = (
    "policyengine-us 2.x computes the Supplemental Poverty Measure (SPM) in "
    "every US household result, and its poverty thresholds depend on where "
    "the household lives. A state alone does not identify an SPM area, so "
    "choose one of:\n"
    "  - the household's county: household={\"state_code\": \"NY\", "
    '"county_fips": "36061"} (a five-digit county FIPS code as a string, '
    "with leading zeros, in the household's state)\n"
    '  - national SPM thresholds: spm={"geography_kind": "national"}\n'
    '  - a fixed SPM area: spm={"geography_kind": "metro", '
    '"geography_id": "35620"}\n'
    "There is no default, as in policyengine.py, the PolicyEngine API and "
    "the PolicyEngine web app, which all require this choice. The county "
    "also feeds county-dependent rules (for one New York household, state "
    "income tax and SNAP differ between New York County and Albany County); "
    "without a county, policyengine-us applies the first county in the "
    "state to those rules."
)


def _validate_us_household(household):
    """Catch US household dicts that would silently be ignored or misread.

    PolicyEngine US takes the state as household-level ``state_code`` (or
    ``state_code_str``) and defaults to CA when it is absent, and takes the
    county from ``county_fips`` without checking it against the state. A bad
    state code, or a county with no state or in another state, therefore
    produced a silently wrong California answer instead of an error.
    """
    if household is None:
        return None
    if not isinstance(household, dict):
        raise ValueError(
            'household must be a dict, e.g. {"state_code": "NY", '
            '"county_fips": "36061"}.'
        )
    household = dict(household)
    states = {}
    for key in US_STATE_KEYS:
        state = household.get(key)
        if state is None:
            continue
        if not isinstance(state, str) or state.upper() not in US_STATE_CODES:
            raise ValueError(
                f"{key} must be a two-letter US state or DC code, got "
                f'{state!r}. Example: {{"state_code": "TX"}}.'
            )
        household[key] = states[key] = state.upper()
    if len(set(states.values())) > 1:
        raise ValueError(
            f"household sets two different states ({states}); give the state "
            'once, e.g. {"state_code": "NY"}.'
        )
    county_fips = household.get("county_fips")
    if county_fips is not None:
        if not isinstance(county_fips, str) or not re.fullmatch(
            r"\d{5}", county_fips
        ):
            raise ValueError(
                "county_fips must be a five-digit county FIPS code given as a "
                f"string, with leading zeros, got {county_fips!r}. Example: "
                '{"state_code": "CA", "county_fips": "06037"}.'
            )
        if not states:
            raise ValueError(
                "county_fips needs the household's state as well: "
                "policyengine-us does not derive the state from the county, "
                "so it would calculate state taxes for California. Example: "
                '{"state_code": "NY", "county_fips": "36061"}.'
            )
        state = next(iter(states.values()))
        if county_fips[:2] != US_STATE_FIPS[state]:
            raise ValueError(
                f"county_fips {county_fips!r} is not in {state}: county FIPS "
                f"codes in {state} start with {US_STATE_FIPS[state]}."
            )
    return household


def _validate_us_spm(spm, household):
    """Check that a US household has an SPM geography, before PE is imported.

    ``spm`` is passed to policyengine.py's ``calculate_household(spm=...)``
    unchanged; policyengine.py validates its full schema. Its default
    ``geography_kind`` is ``county``, which reads the household's
    ``county_fips``: without one, every default output raises
    SPM_GEOGRAPHY_REQUIRED from inside the model run. This check fails first
    with the choices spelled out.
    """
    if spm is not None and not isinstance(spm, dict):
        raise ValueError(
            "spm must be a dict, e.g. {\"geography_kind\": \"national\"}.\n"
            + _US_GEOGRAPHY_HELP
        )
    geography_kind = (spm or {}).get("geography_kind", "county")
    if geography_kind not in US_SPM_GEOGRAPHY_KINDS:
        raise ValueError(
            f"spm geography_kind must be one of {list(US_SPM_GEOGRAPHY_KINDS)}"
            f", got {geography_kind!r}.\n" + _US_GEOGRAPHY_HELP
        )
    if geography_kind == "county" and not (household or {}).get("county_fips"):
        raise ValueError(
            "US households need an SPM geography.\n" + _US_GEOGRAPHY_HELP
        )
    return dict(spm) if spm else None


def _pe_spm_summary(result) -> dict:
    """The SPM selection a US household run used, from policyengine.py's
    receipt. The full receipt is several hundred kilobytes per household (it
    carries the whole forecast artifact's diagnostics), so only the resolved
    selection and the SPM area each year was measured in are returned."""
    provenance = result["provenance"]
    receipt = provenance.get("spm") or {}
    return {
        "selection": dict(provenance.get("spm_config") or {}),
        "forecast_id": receipt.get("forecast_id"),
        "areas": [
            {
                "year": entry.get("year"),
                "kind": entry.get("geography", {}).get("kind"),
                "area_id": entry.get("geography", {}).get("area_id"),
                "name": entry.get("geography", {}).get("name"),
            }
            for entry in receipt.get("geographies", [])
        ],
    }


def _validate_household_inputs(country, people, household, spm):
    """Validate everything a household run needs that is checkable without
    importing PolicyEngine, so bad input fails fast with a clear ValueError
    even where PE is not installed (matches pe_population_impact and lets the
    wiring tests run without the heavy dependency)."""
    country = _validate_country(country)
    people = _validate_people(people)
    if country == "us":
        household = _validate_us_household(household)
        spm = _validate_us_spm(spm, household)
    elif spm is not None:
        raise ValueError(
            "spm selects the US Supplemental Poverty Measure geography and is "
            "US only; leave it out for UK households."
        )
    return country, people, household, spm


def _household_system(country):
    """The tax-benefit system a household run uses: the country model's own,
    since policyengine.py's calculate_household gives its simulation none."""
    if country == "uk":
        from policyengine_uk.system import system

        return system
    from policyengine_us import Simulation

    return Simulation.default_tax_benefit_system_instance


def _read_household_numbers(country, people, **groups):
    """Return people, then each group, with their number inputs as numbers.

    A name the model doesn't have stays as given: policyengine.py ignores
    ``id`` and refuses any other, suggesting the nearest name it knows.
    """
    system = _household_system(country)

    def known(record):
        return {k: v for k, v in record.items() if k in system.variables}

    given = {name: group for name, group in groups.items()
             if isinstance(group, dict)}
    read = read_number_inputs(
        {
            "people": {i: known(person) for i, person in enumerate(people)},
            **{name: known(group) for name, group in given.items()},
        },
        system,
    )
    for name, group in given.items():
        groups[name] = {**group, **read[name]}
    people = [{**person, **read["people"][i]} for i, person in enumerate(people)]
    return people, *groups.values()


def _pe_run(country, people, year, reform, benunit, tax_unit, household, spm=None):
    country, people, household, spm = _validate_household_inputs(
        country, people, household, spm
    )
    if reform is not None:
        reform = validate_reform(reform)
    pe = _import_pe()
    if country == "uk":
        people, benunit, household = _read_household_numbers(
            country, people, benunit=benunit, household=household
        )
        return pe.uk.calculate_household(
            people=people, benunit=benunit, household=household,
            year=int(year), reform=reform,
        )
    if country == "us":
        people, tax_unit, household = _read_household_numbers(
            country, people, tax_unit=tax_unit, household=household
        )
        return pe.us.calculate_household(
            people=people, tax_unit=tax_unit, household=household,
            year=int(year), reform=reform, spm=spm,
        )
    raise ValueError(f"country must be 'uk' or 'us', got {country!r}")


def _pe_summary(country, result) -> dict:
    """Key headline outputs, robust across UK/US result shapes."""
    hh = result.household
    if country == "uk":
        return {
            "income_tax_by_person": [_pe_jsonify(p.income_tax) for p in result.person],
            "national_insurance_by_person": [
                _pe_jsonify(p.national_insurance) for p in result.person
            ],
            "household_net_income": _pe_jsonify(hh.hbai_household_net_income),
            "household_tax": _pe_jsonify(hh.household_tax),
            "household_benefits": _pe_jsonify(hh.household_benefits),
            "universal_credit": _pe_jsonify(result.benunit.universal_credit),
            "child_benefit": _pe_jsonify(result.benunit.child_benefit),
        }
    return {
        "federal_income_tax": _pe_jsonify(result.tax_unit.income_tax),
        "employee_payroll_tax": _pe_jsonify(result.tax_unit.employee_payroll_tax),
        "state_income_tax": _pe_jsonify(result.tax_unit.state_income_tax),
        "ctc": _pe_jsonify(result.tax_unit.ctc),
        "eitc": _pe_jsonify(result.tax_unit.eitc),
        "household_net_income": _pe_jsonify(hh.household_net_income),
        "household_tax": _pe_jsonify(hh.household_tax),
        "household_benefits": _pe_jsonify(hh.household_benefits),
    }


def pe_household(
    country: str,
    people: list[dict],
    year: int = 2026,
    reform: dict | None = None,
    benunit: dict | None = None,
    tax_unit: dict | None = None,
    household: dict | None = None,
    spm: dict | None = None,
) -> dict:
    """Calculate taxes and benefits for a custom household with PolicyEngine.

    country: 'uk' or 'us'. people: list of person dicts, e.g.
    [{"age": 35, "employment_income": 50000}]. reform: optional
    {"gov.param.path": value} dict. UK groups people into a benunit; US uses
    tax_unit (e.g. {"filing_status": "SINGLE"}) and household
    (e.g. {"state_code": "NY", "county_fips": "36061"}; the state defaults
    to CA if omitted). A US household needs an SPM geography: either its
    county_fips, or spm={"geography_kind": "national"} (or a "metro" SPM
    area); spm is passed to policyengine.py's calculate_household.
    """
    country = _validate_country(country)
    result = _pe_run(
        country, people, year, reform, benunit, tax_unit, household, spm
    )
    out = {
        "country": country,
        "year": int(year),
        "currency": "GBP" if country == "uk" else "USD",
        "reform": dict(reform) if reform else None,
        "summary": _pe_summary(country, result),
        "person": [_pe_entity_dict(p) for p in result.person],
        "household": _pe_entity_dict(result.household),
        "provenance": _provenance(
            model_id="pe-microsim",
            distribution="policyengine-uk" if country == "uk" else "policyengine-us",
            data_vintage=f"{year} policy parameters",
            baseline="current law" if not reform else "submitted reform",
        ),
    }
    if country == "uk":
        out["benunit"] = _pe_entity_dict(result.benunit)
    else:
        out["tax_unit"] = _pe_entity_dict(result.tax_unit)
        out["spm_unit"] = _pe_entity_dict(result.spm_unit)
        out["spm"] = _pe_spm_summary(result)
    return out


def pe_household_impact(
    country: str,
    people: list[dict],
    reform: dict,
    year: int = 2026,
    benunit: dict | None = None,
    tax_unit: dict | None = None,
    household: dict | None = None,
    spm: dict | None = None,
) -> dict:
    """Baseline vs reform for one household: what does this reform do to
    this family? Returns baseline and reform summaries plus their deltas.
    Arguments are as in pe_household; a US household needs an SPM geography
    (county_fips in household, or spm)."""
    reform = validate_reform(reform)
    country, people, household, spm = _validate_household_inputs(
        country, people, household, spm
    )
    base_result = _pe_run(
        country, people, year, None, benunit, tax_unit, household, spm
    )
    base = _pe_summary(country, base_result)
    ref = _pe_summary(
        country,
        _pe_run(country, people, year, reform, benunit, tax_unit, household, spm),
    )

    def _delta(b, r):
        if isinstance(b, list):
            return [round(rv - bv, 2) for bv, rv in zip(b, r)]
        if isinstance(b, (int, float)) and isinstance(r, (int, float)):
            return round(r - b, 2)
        return None

    deltas = {k: _delta(base[k], ref[k]) for k in base}
    out = {
        "country": country,
        "year": int(year),
        "currency": "GBP" if country == "uk" else "USD",
        "reform": dict(reform),
        "baseline": base,
        "with_reform": ref,
        "change": deltas,
        "net_income_change": deltas.get("household_net_income"),
        "provenance": _provenance(
            model_id="pe-microsim",
            distribution="policyengine-uk" if country == "uk" else "policyengine-us",
            data_vintage=f"{year} policy parameters",
            baseline="current law compared with submitted reform",
        ),
    }
    if country == "us":
        # Both runs use the same selection; report it once.
        out["spm"] = _pe_spm_summary(base_result)
    return out


# ---------------------------------------------------------------------------
# PolicyEngine population-level reform scoring
# ---------------------------------------------------------------------------
#
# Runs the reform against the full representative household microdata
# (UK: enhanced FRS, ~125MB download from a private HuggingFace repo the
# first time — set HUGGING_FACE_TOKEN; US: policyengine's certified default,
# Microcosm US 2024, a public CPS-based build). Measured on
# the UK 2026 enhanced FRS (53,508 households) under policyengine 4.x: ~6s
# per simulation run, ~1.8GB peak RSS, ~92MB derived per-year .h5 on disk.
# Under policyengine 6.11.1 a hosted call takes two to three minutes (15 Nov
# 2026), part of it a second run of each simulation that _pe_register_run
# now avoids. The baseline simulation is cached in-process per (country,
# year, dataset), so repeat reform scores only pay the reform run.

PE_POP_DEFAULT_DATASET = {"uk": "enhanced_frs_2023_24", "us": None}

# (country, year, dataset_name) -> (dataset_obj, baseline_simulation)
_PE_POP_BASELINE_CACHE: dict[tuple[str, int, str | None], tuple] = {}


def _pe_pop_data_folder() -> str:
    import os

    # Mirrors where the hosted Modal volume is mounted.
    return os.environ.get(
        "POLICYENGINE_MACRO_PE_DATA_DIR",
        os.path.expanduser("~/.cache/policyengine-macro/policyengine-data"),
    )


def _pe_pop_extra_variables(country: str) -> dict:
    # gov_balance (tax minus spending, includes CGT and employer NI) is the
    # UK budget headline; it is not in the model's default output set.
    return {"household": ["gov_balance", "gov_tax"]} if country == "uk" else {}


def _pe_pop_dataset(pe, country: str, year: int, dataset: str | None):
    """Download/build (first call) and load the population dataset."""
    module = getattr(pe, country)
    name = dataset or PE_POP_DEFAULT_DATASET[country]
    kwargs = {"years": [int(year)], "data_folder": _pe_pop_data_folder()}
    if name is not None:
        kwargs["datasets"] = [name]
    try:
        datasets = module.ensure_datasets(**kwargs)
    except Exception as e:
        import os

        hint = ""
        if country == "uk" and not (
            os.environ.get("HUGGING_FACE_TOKEN") or os.environ.get("HF_TOKEN")
        ):
            hint = (
                " The UK population microdata lives in a private HuggingFace"
                " repo: set HUGGING_FACE_TOKEN to a token from an account"
                " with access to policyengine/policyengine-uk-data-private."
            )
        raise RuntimeError(
            f"Could not obtain the {country.upper()} population dataset "
            f"{name!r} for {year} ({type(e).__name__}: {e}).{hint}"
        ) from e
    for ds in datasets.values():
        if int(ds.year) == int(year):
            return ds
    raise RuntimeError(
        f"ensure_datasets returned no dataset for year {year}: "
        f"{sorted(datasets)}"
    )


def _pe_register_run(sim) -> None:
    """Tell policyengine a simulation has already been run.

    ``calculate_decile_impacts`` calls ``Simulation.ensure()`` on the
    simulations it is given. ``ensure()`` looks only in policyengine's own
    in-process cache and then for a saved output file; a simulation finished
    with ``run()`` is in neither, so it is run a second time and its ~27 MB
    output is written beside the input dataset (on the hosted server, the
    shared Modal volume, under a random name that is never read again).
    Registering the finished run makes ``ensure()`` reuse it: one run per
    simulation and no file written. Pinned to policyengine 6.11.1's
    ``policyengine.core.simulation._cache``; if that name moves, this does
    nothing and behaviour falls back to the old double run.
    """
    try:
        from policyengine.core import simulation as _pe_simulation
    except ImportError:
        return
    cache = getattr(_pe_simulation, "_cache", None)
    if cache is None or getattr(sim, "output_dataset", None) is None:
        return
    cache.add(sim.storage_id, sim)


def _pe_pop_baseline(country: str, year: int, dataset: str | None):
    """Dataset + baseline simulation, cached in-process."""
    key = (country, int(year), dataset)
    if key in _PE_POP_BASELINE_CACHE:
        return _PE_POP_BASELINE_CACHE[key]
    pe = _import_pe()
    from policyengine.core import Simulation

    ds = _pe_pop_dataset(pe, country, year, dataset)
    sim = Simulation(
        dataset=ds,
        tax_benefit_model_version=getattr(pe, country).model,
        extra_variables=_pe_pop_extra_variables(country),
    )
    sim.run()
    _pe_register_run(sim)
    _PE_POP_BASELINE_CACHE[key] = (ds, sim)
    return ds, sim


def _pe_pop_sum(sim, variable: str, entity: str = "household") -> float:
    from policyengine.outputs.aggregate import Aggregate, AggregateType

    agg = Aggregate(
        simulation=sim, variable=variable,
        aggregate_type=AggregateType.SUM, entity=entity,
    )
    agg.run()
    return float(agg.result)


def _pe_pop_outcomes(country: str, base, ref) -> dict:
    """Budget, net-income and decile deltas of a counterfactual vs baseline.

    Shared measurement core of pe_population_impact (reform runs) and
    _pe_population_incidence (macro-shock runs): everything here is
    counterfactual-minus-baseline, whatever produced the counterfactual.
    """
    from policyengine.outputs.decile_impact import calculate_decile_impacts

    if country == "uk":
        budget_bn = (
            _pe_pop_sum(ref, "gov_balance") - _pe_pop_sum(base, "gov_balance")
        ) / 1e9
        budget_basis = (
            "change in gov_balance (all modelled taxes incl. CGT and "
            "employer NI, minus benefit spending)"
        )
    else:
        d_tax = _pe_pop_sum(ref, "household_tax") - _pe_pop_sum(base, "household_tax")
        d_ben = (
            _pe_pop_sum(ref, "household_benefits")
            - _pe_pop_sum(base, "household_benefits")
        )
        budget_bn = (d_tax - d_ben) / 1e9
        budget_basis = "change in household_tax minus change in household_benefits"

    net_income_change_bn = (
        _pe_pop_sum(ref, "household_net_income")
        - _pe_pop_sum(base, "household_net_income")
    ) / 1e9

    # Measure the change in household_net_income (which, unlike the UK's
    # HBAI income concept, moves under e.g. CGT reforms), grouped by the
    # baseline income decile.
    decile_kwargs = {
        "income_variable": "household_net_income",
        "entity": "household",
    }
    if country == "uk":
        decile_kwargs["decile_variable"] = "household_income_decile"
    deciles = calculate_decile_impacts(
        baseline_simulation=base, reform_simulation=ref, **decile_kwargs
    )
    decile_rows, winners, losers = [], 0.0, 0.0
    for d in deciles.outputs:
        avg_change = float(d.reform_mean - d.baseline_mean)
        decile_rows.append(
            {
                "decile": int(d.decile),
                "avg_income_change": round(avg_change, 2),
                # Change in the decile's mean income, in percent. (The
                # library's DecileImpact.relative_change is the mean of
                # per-household percent changes, which tiny-income outliers
                # dominate.)
                "relative_change_pct": round(
                    100 * avg_change / d.baseline_mean, 3
                ) if d.baseline_mean else None,
                "count_better_off": int(d.count_better_off),
                "count_worse_off": int(d.count_worse_off),
            }
        )
        # Accumulate the SAME integers the decile rows display, so the
        # headline totals always equal the sum of the rows (truncating the
        # floats independently let them disagree).
        winners += int(d.count_better_off)
        losers += int(d.count_worse_off)

    return {
        "budgetary_impact_bn": round(budget_bn, 3),
        "budgetary_impact_basis": budget_basis,
        "household_net_income_change_bn": round(net_income_change_bn, 3),
        "decile_impacts": decile_rows,
        "winners": int(winners),
        "losers": int(losers),
    }


def pe_population_impact(
    country: str = "uk",
    reform: dict | None = None,
    year: int = 2026,
    dataset: str | None = None,
    reform_modifier=None,
) -> dict:
    """Score a reform against the whole population with PolicyEngine.

    Runs baseline and reform microsimulations over representative household
    microdata (UK: enhanced FRS; US: Microcosm US 2024) and returns the budgetary
    impact — the change in government revenue net of spending, in £bn/$bn
    per year (positive = the reform raises revenue) — plus income-decile
    impacts and winner/loser counts.

    reform is a flat {parameter_path: value} dict, e.g. equalising CGT with
    income tax rates: {"gov.hmrc.cgt.basic_rate": 0.20,
    "gov.hmrc.cgt.higher_rate": 0.40, "gov.hmrc.cgt.additional_rate": 0.45}.

    The baseline simulation is cached in-process per (country, year,
    dataset). UK data needs HUGGING_FACE_TOKEN on first download.

    ``reform_modifier`` (internal; used by dynamic_population_reform_impact)
    is an optional callable applied to the underlying engine simulation of
    the REFORM run only, attached via the engine's supported
    ``Dynamic(simulation_modifier=...)`` hook. The baseline — cached and
    shared with static scores — NEVER sees it, which is the structural
    guarantee that a macro overlay is applied exactly once, to the reform
    side only.
    """
    reform = validate_reform(reform)
    country = _validate_country(country)
    if reform_modifier is not None and country == "us":
        raise ValueError("the US engine ignores simulation modifiers")

    ds, base = _pe_pop_baseline(country, year, dataset)
    pe = _import_pe()
    from policyengine.core import Simulation

    ref_kwargs = {}
    if reform_modifier is not None:
        from policyengine.core import Dynamic

        ref_kwargs["dynamic"] = Dynamic(
            name="policyengine-macro EconomicAssumptions overlay",
            simulation_modifier=reform_modifier,
            # Exogenous macro input scaling, not a behavioural response:
            # do not trigger the engine's labour-supply-response outputs.
            affects_labor_supply_response=False,
        )
    ref = Simulation(
        dataset=ds,
        tax_benefit_model_version=getattr(pe, country).model,
        policy=dict(reform),
        extra_variables=_pe_pop_extra_variables(country),
        **ref_kwargs,
    )
    ref.run()
    _pe_register_run(ref)

    outcomes = _pe_pop_outcomes(country, base, ref)
    budget_bn = outcomes["budgetary_impact_bn"]

    sym = "£" if country == "uk" else "$"
    out = {
        "model": "PolicyEngine population microsimulation",
        "provenance": _provenance(
            model_id="pe-microsim",
            distribution="policyengine",
            data_vintage=ds.name,
            baseline=f"baseline policy for {year}",
        ),
        "country": country,
        "year": int(year),
        "dataset": ds.name,
        "n_households": int(len(ds.data.household)),
        "currency": "GBP" if country == "uk" else "USD",
        "reform": dict(reform),
        **outcomes,
        "headline": (
            f"The reform {'raises' if budget_bn >= 0 else 'costs'} "
            f"{sym}{abs(budget_bn):.1f}bn/year in {year}."
        ),
    }
    out["score"] = _pop_score_block(out)
    return out


# The parameter that carries a flat change in the tax on wages: the employee
# Medicare rate is a single uncapped rate on all payroll-taxable wages, which
# is the shape of HANK's labour tax. Only the CHANGE comes from the macro
# model; the statutory rate stays underneath it.
US_FLAT_WAGE_TAX_PARAMETER = "gov.irs.payroll.medicare.rate.employee"

# What the US overlay leaves out, for the caveats of both US incidence tools.
US_EARNINGS_OVERLAY_CAVEAT = (
    "only employment income is scaled: other inputs tied to earnings, such as "
    "pension contributions, tips and overtime, stay at their baseline amounts"
)
US_LABOUR_TAX_CAVEAT = (
    "the labour-tax change is applied through the employee Medicare rate, "
    "which also feeds the refundable child tax credit for families with three "
    "or more children, so part of the change can come back to them as credit"
)


def _us_flat_wage_tax_policy(year: int, change_pp: float) -> dict:
    """{parameter: rate} adding ``change_pp`` to the tax on all US wages."""
    node = _household_system("us").parameters(f"{int(year)}-01-01")
    for part in US_FLAT_WAGE_TAX_PARAMETER.split("."):
        node = getattr(node, part)
    return {US_FLAT_WAGE_TAX_PARAMETER: float(node) + float(change_pp) / 100.0}


def _us_scaled_earnings_dataset(ds, factor: float):
    """An in-memory copy of a US dataset with employment income scaled.

    The US engine ignores ``Dynamic(simulation_modifier=...)``, so the
    overlay has to be in the data it reads. ``ds`` is shared with the cached
    baseline and is never changed.
    """
    import pandas as pd
    from microdf import MicroDataFrame

    from policyengine_macro.assumptions import SCALED_INPUT_VARIABLES

    person = pd.DataFrame(ds.data.person).copy()
    for name in SCALED_INPUT_VARIABLES:
        if name in person.columns:
            person[name] = person[name] * factor
            break
    else:
        raise RuntimeError(
            f"the US dataset has no employment-income input among "
            f"{SCALED_INPUT_VARIABLES}; the earnings factor cannot be applied"
        )
    # No filepath: a derived copy must never be saved over the shared file.
    return ds.model_copy(update={
        "id": f"{ds.id}_earnings_x{factor}",
        "filepath": None,
        "data": ds.data.model_copy(update={
            "person": MicroDataFrame(person, weights="person_weight"),
        }),
    })


def _check_earnings_moved(base, shocked, factor: float) -> None:
    """Refuse a result whose earnings overlay did not reach the microsim."""
    before = _pe_pop_sum(base, "employment_income", "person")
    after = _pe_pop_sum(shocked, "employment_income", "person")
    moved = after / before - 1.0 if before else 0.0
    if abs(moved - (factor - 1.0)) > 0.05 * abs(factor - 1.0) + 1e-6:
        raise RuntimeError(
            f"the earnings factor {factor} did not reach the microsim: "
            f"employment income moved {100 * moved:+.4f}%. Refusing to "
            "return a result without its earnings change."
        )


def _pe_population_incidence(
    country: str,
    year: int,
    dataset: str | None,
    modifier,
    label: str,
    labour_tax_change_pp: float | None = None,
) -> dict:
    """Population-level incidence of a macro shock: NO reform involved.

    Runs the cached stock baseline against a second simulation that differs
    ONLY by the macro overlay, which scales the employment-income inputs —
    in the UK through ``Dynamic(simulation_modifier=...)`` (assumptions.py),
    in the US in a copy of the dataset, because the US engine drops a
    modifier without an error — and measures
    the same outcomes as pe_population_impact. budgetary_impact_bn is the
    change in the government balance caused by the macro shock through the
    automatic stabilizers (a negative earnings shock reduces tax revenue
    and raises means-tested benefits), NOT the cost of any reform: policy
    is identical on both sides.

    ``modifier`` may be None (a no-op macro result): the shocked simulation
    is then construction-identical to the baseline and every delta is zero
    by design — callers surface that as the honest null, not an error.
    Deliberately NOT routed through validate_reform: there is no reform.

    ``labour_tax_change_pp`` (US only) adds a flat change to the tax rate on
    all wages in the shocked run: the financing HANK's households pay
    (macro #214). The result then also splits the budget change into that
    tax's revenue and the rest.
    """
    country = _validate_country(country)
    if labour_tax_change_pp and country != "us":
        raise ValueError("labour_tax_change_pp is implemented for the US only")
    ds, base = _pe_pop_baseline(country, year, dataset)
    pe = _import_pe()
    from policyengine.core import Simulation

    kwargs = {}
    if modifier is not None and country == "us":
        ds = _us_scaled_earnings_dataset(ds, modifier.earnings_factor)
    elif modifier is not None:
        from policyengine.core import Dynamic

        kwargs["dynamic"] = Dynamic(
            name=label,
            simulation_modifier=modifier,
            # Exogenous macro input scaling, not a behavioural response.
            affects_labor_supply_response=False,
        )
    extra_variables = _pe_pop_extra_variables(country)
    if labour_tax_change_pp:
        kwargs["policy"] = _us_flat_wage_tax_policy(year, labour_tax_change_pp)
        extra_variables = {**extra_variables,
                           "person": ["payroll_tax_gross_wages"]}
    shocked = Simulation(
        dataset=ds,
        tax_benefit_model_version=getattr(pe, country).model,
        extra_variables=extra_variables,
        **kwargs,
    )
    shocked.run()
    _pe_register_run(shocked)
    if modifier is not None:
        _check_earnings_moved(base, shocked, modifier.earnings_factor)

    outcomes = _pe_pop_outcomes(country, base, shocked)
    budget_bn = outcomes["budgetary_impact_bn"]
    through = "Through the automatic stabilizers"
    policy_note = "policy unchanged"
    if labour_tax_change_pp:
        tax_bn = round(
            labour_tax_change_pp / 100.0
            * _pe_pop_sum(shocked, "payroll_tax_gross_wages", "person") / 1e9,
            3,
        )
        outcomes["budgetary_impact_split_bn"] = {
            "labour_tax_financing": tax_bn,
            "automatic_stabilizers": round(budget_bn - tax_bn, 3),
        }
        through += " and the model's labour-tax financing"
        policy_note = (
            f"labour tax {labour_tax_change_pp:+.2f}pp, worth "
            f"{'-' if tax_bn < 0 else '+'}${abs(tax_bn):.1f}bn; "
            "other policy unchanged"
        )
    sym = "£" if country == "uk" else "$"
    return {
        "model": "PolicyEngine population microsimulation (macro-shock incidence)",
        "provenance": _provenance(
            model_id="pe-microsim",
            distribution="policyengine",
            data_vintage=ds.name,
            baseline=f"baseline policy for {year}",
        ),
        "country": country,
        "year": int(year),
        "dataset": ds.name,
        "n_households": int(len(ds.data.household)),
        "currency": "GBP" if country == "uk" else "USD",
        "shock_label": label,
        **outcomes,
        "headline": (
            f"{through}, the macro shock "
            f"{'improves' if budget_bn >= 0 else 'worsens'} the government "
            f"balance by {sym}{abs(budget_bn):.1f}bn/year in {year} "
            f"({policy_note})."
        ),
    }


# ---------------------------------------------------------------------------
# OG-UK overlapping-generations adapters (steady state only)
# ---------------------------------------------------------------------------
#
# Cheapest sensible configuration, which is oguk's own default: pooled ages
# (one tax function for all ages), single representative sector (M=1),
# steady-state comparison only (no transition path). A single solve —
# PolicyEngine microdata calibration + OG-Core SS solve — takes minutes of
# CPU, so the baseline solve is cached at module level per (start_year,
# max_iter) and reused across reform scores in the same process.

_OG_BASELINE_CACHE: dict[tuple[int, int], object] = {}

OG_DEFAULT_MAX_ITER = 250


def _import_oguk():
    try:
        from oguk import map_to_real_world, solve_steady_state
    except ImportError as e:
        raise ImportError(
            "The OG-UK package `oguk` is not importable. Install it with: "
            "pip install git+https://github.com/PSLmodels/OG-UK"
        ) from e
    return solve_steady_state, map_to_real_world


def _og_build_policy(reform: dict, start_year: int):
    """Build a PolicyEngine Policy from a {parameter_path: value} reform."""
    from datetime import datetime

    from policyengine.core import ParameterValue, Policy
    from policyengine.tax_benefit_models.uk import uk_latest

    default_start = datetime(int(start_year), 1, 1)
    values = []
    for path, spec in reform.items():
        # validate_reform leaves flat values as scalars and dated values as
        # {"YYYY-MM-DD": value}; both are supported here.
        dated = spec if isinstance(spec, dict) else {None: spec}
        for date_key, value in dated.items():
            start = (
                default_start
                if date_key is None
                else datetime.strptime(str(date_key), "%Y-%m-%d")
            )
            values.append(
                ParameterValue(
                    parameter=uk_latest.get_parameter(path),
                    value=value,
                    start_date=start,
                )
            )
    return Policy(
        name=", ".join(f"{p} = {v}" for p, v in reform.items()),
        parameter_values=values,
    )


def _og_solve(solve_fn, **kwargs):
    """Run an oguk steady-state solve, failing fast with an actionable error.

    oguk's calibration builds tax functions from the PolicyEngine
    enhanced-FRS UK microdata, downloaded via
    policyengine.tax_benefit_models.uk.ensure_datasets. Known environment
    failures are translated into clear messages: (a) no HuggingFace access to
    the dataset — set HUGGING_FACE_TOKEN; (b) policyengine-uk >= 2.89 renamed
    the dataset keys from enhanced_frs_2023_24_<year> to populace_uk_*, which
    makes oguk 0.3.2 (pinning policyengine-uk==2.88.0) fail with a KeyError.
    """
    try:
        return solve_fn(**kwargs)
    except KeyError as e:
        raise RuntimeError(
            "OG-UK calibration could not find the PolicyEngine enhanced-FRS "
            f"microdata dataset (missing dataset key {e}). Likely causes: "
            "(a) no access to the enhanced-FRS dataset on HuggingFace — set "
            "HUGGING_FACE_TOKEN to a token with access "
            "(policyengine.tax_benefit_models.uk.ensure_datasets downloads "
            "it); (b) incompatible policyengine-uk version — oguk 0.3.2 "
            "requires policyengine-uk==2.88.0 (>= 2.89 renamed the datasets)"
            ": pip install 'policyengine-uk==2.88.0'."
        ) from e


def _og_solve_baseline(start_year: int, max_iter: int, use_cache: bool = True):
    solve_steady_state, _ = _import_oguk()
    key = (int(start_year), int(max_iter))
    if use_cache and key in _OG_BASELINE_CACHE:
        return _OG_BASELINE_CACHE[key]
    ss = _og_solve(
        solve_steady_state, start_year=int(start_year), max_iter=int(max_iter)
    )
    if use_cache:
        _OG_BASELINE_CACHE[key] = ss
    return ss


def _og_ss_dict(ss) -> dict:
    """SteadyStateResult -> plain dict (model units), FULL PRECISION.

    No rounding here: the dynamic overlay computes reform/baseline ratios
    from these values, and 4dp rounding quantized small reforms to an exact
    factor of 1.0 — silently returning static results as dynamic (Sol
    review of #72, blocking #2). Round for display only, at the CLI."""
    return {k: float(v) for k, v in ss.model_dump().items()}


def og_baseline(start_year: int = 2026, max_iter: int = OG_DEFAULT_MAX_ITER) -> dict:
    """Baseline long-run steady state of the OG-UK overlapping-generations model.

    Solves (or reuses a cached) baseline steady state under the simplest
    assumptions: pooled-age tax functions, single representative firm/sector.
    Returns model-unit aggregates (r, w, Y, K, L, C, I, G, tax_revenue, debt).
    """
    ss = _og_solve_baseline(start_year, max_iter)
    return {
        "model": "OG-UK overlapping generations (steady state)",
        "provenance": _provenance(
            model_id="og-uk",
            distribution="oguk",
            data_vintage="OG-UK packaged calibration inputs",
            baseline=f"steady state starting {start_year}",
        ),
        "assumptions": "pooled ages, single representative sector, "
                       "steady state only",
        "start_year": int(start_year),
        "max_iter": int(max_iter),
        "steady_state_model_units": _og_ss_dict(ss),
    }


def og_score_reform(
    reform: dict,
    start_year: int = 2026,
    max_iter: int = OG_DEFAULT_MAX_ITER,
    baseline_cache: bool = True,
) -> dict:
    """Score a PolicyEngine parametric reform with the OG-UK OLG model.

    ``reform`` is the suite's shared reform shape — a flat
    {parameter_path: value} dict, the same one pe_population_impact and the
    household tools take. Solves baseline (module-level cached) and reform
    steady states, and maps the long-run changes to real-world £bn via
    oguk.map_to_real_world.
    """
    reform = validate_reform(reform)
    solve_steady_state, map_to_real_world = _import_oguk()
    policy = _og_build_policy(dict(reform), int(start_year))
    baseline_ss = _og_solve_baseline(start_year, max_iter, use_cache=baseline_cache)
    reform_ss = _og_solve(
        solve_steady_state, start_year=int(start_year), policy=policy,
        max_iter=int(max_iter),
    )
    impact = map_to_real_world(baseline_ss, reform_ss)
    imp = impact.model_dump()
    out = {
        "model": "OG-UK overlapping generations (steady state)",
        "provenance": _provenance(
            model_id="og-uk",
            distribution="oguk",
            data_vintage="OG-UK packaged calibration inputs",
            baseline=f"steady state starting {start_year}",
        ),
        "assumptions": "pooled ages, single representative sector, "
                       "long-run steady-state comparison (not a budget-window "
                       "costing)",
        "reform": dict(reform),
        "start_year": int(start_year),
        "impact": {
            "levels_bn": {k: imp[k] for k in
                          ("gdp", "consumption", "investment", "government",
                           "tax_revenue", "debt")},
            "changes_bn": {k: imp[k] for k in imp if k.endswith("_change")},
            "changes_pct": {k: imp[k] for k in imp if k.endswith("_pct")},
            "interest_rate": {"baseline": imp["r_baseline"],
                              "reform": imp["r_reform"]},
        },
        "baseline_steady_state_model_units": _og_ss_dict(baseline_ss),
        "reform_steady_state_model_units": _og_ss_dict(reform_ss),
    }
    out["score"] = _og_score_block(out)
    return out


# ---------------------------------------------------------------------------
# Common ScoreResult schema across all scoring adapters (issue #10)
# ---------------------------------------------------------------------------
#
# Every scoring entry point (og_score_reform, obr_score_reform,
# pe_population_impact) returns its existing model-specific dict UNCHANGED
# plus a "score" key holding this common, pydantic-validated shape — additive,
# so existing consumers keep working while comparisons across model classes
# ("the same reform through different models, side by side") have one
# programmatic object. Emitted as .model_dump() dicts, per this module's
# plain-dicts-out convention.

SCORE_QUANTITIES = (
    "gdp", "consumption", "investment", "government", "revenue", "debt"
)


class ScoreQuantity(BaseModel):
    """One model quantity with enough metadata to assess comparability.

    A shared name does not make two values like-for-like: units, basis,
    time_basis, and comparability must all be inspected.
    """

    level_bn: float | None = None
    delta_bn: float | None = None
    delta_pct: float | None = None
    units: str = Field(min_length=1)
    unit_code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    basis: str
    time_basis: str
    price_basis: str
    geography: str = Field(pattern=r"^[a-z]{2}$")
    baseline_definition: str
    uncertainty: str
    comparability: str = Field(
        default="related-not-like-for-like",
        pattern=r"^(comparable|related-not-like-for-like|not-comparable)$"
    )


class ScoreDistribution(BaseModel):
    """Distributional block; only the microsim fills it today."""

    decile_impacts: list[dict]
    winners: int
    losers: int


class ScoreProvenance(BaseModel):
    """Mandatory, validated identity and reproduction metadata."""

    model_config = ConfigDict(protected_namespaces=())

    model_id: str = Field(min_length=1)
    package: str = Field(min_length=1)
    package_version: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    adapter_version: str = Field(min_length=1)
    source_url: HttpUrl
    source_revision: str = Field(min_length=1)
    data_vintage: str = Field(min_length=1)
    baseline_vintage: str = Field(min_length=1)
    baseline: str = Field(min_length=1)
    estimation_sample: str | None = None
    run_at: datetime
    reproducibility: str = Field(min_length=1)

    @field_validator("run_at")
    @classmethod
    def timestamp_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("run_at must be timezone-aware")
        return value


class ScoreResult(BaseModel):
    """The common result shape for every scoring adapter (issue #10)."""

    model_config = ConfigDict(protected_namespaces=())

    model: str        # canonical registry id
    model_class: str  # "microsim" | "semi-structural" | "olg-ge"
    analysis_type: str
    result_type: str = Field(
        pattern=r"^(forecast|scenario|historical-estimate|calibration|illustration)$"
    )
    country: str
    reform: dict
    baseline: str
    provenance: ScoreProvenance
    horizon: str      # "steady-state" | "quarterly window ..." | "annual ..."
    quantities: dict[str, ScoreQuantity]
    assumptions: list[str] = Field(min_length=1)
    caveats: list[str] = Field(min_length=1)
    validation: list[str] = Field(min_length=1)
    warnings: list[str] = Field(default_factory=list)
    uncertainty: dict | None = None      # bands where the model produces them
    distributional: ScoreDistribution | None = None

    @field_validator("provenance")
    @classmethod
    def provenance_matches_model(cls, value: ScoreProvenance, info):
        model = info.data.get("model")
        if model and value.model_id != model:
            raise ValueError("provenance model_id must match result model")
        return value


def _og_score_block(res: dict) -> dict:
    """Common ScoreResult from an og_score_reform payload."""
    imp = res["impact"]
    units = "GBP bn per year, long-run steady state"
    q = {}
    for k in ("gdp", "consumption", "investment", "government",
              "tax_revenue", "debt"):
        name = "revenue" if k == "tax_revenue" else k
        q[name] = ScoreQuantity(
            level_bn=imp["levels_bn"][k],
            delta_bn=imp["changes_bn"][f"{k}_change"],
            delta_pct=imp["changes_pct"][f"{k}_pct"],
            units=units,
            unit_code="GBP_BN",
            basis="oguk.map_to_real_world baseline-vs-reform steady states",
            time_basis="long-run annual steady-state level",
            price_basis="real, model calibration basis",
            geography="uk",
            baseline_definition=f"OG-UK steady state starting {res.get('start_year', 2026)}",
            uncertainty="not estimated; sensitivity analysis required",
        )
    start_year = int(res.get("start_year", 2026))
    return ScoreResult(
        model="og-uk",
        model_class="olg-ge",
        analysis_type="long-run structural reform",
        result_type="scenario",
        country="uk",
        reform=res["reform"],
        baseline=f"OG-UK steady state starting {start_year}",
        provenance=_provenance(
            model_id="og-uk",
            distribution="oguk",
            data_vintage="OG-UK packaged calibration inputs",
            baseline=f"steady state starting {start_year}",
        ),
        horizon="steady-state",
        quantities=q,
        assumptions=[res["assumptions"]],
        caveats=[
            "long-run steady-state comparison, not a budget-window costing",
        ],
        validation=["calibrated counterfactual; solver and calibration tests"],
    ).model_dump(mode="json")


def _pop_score_block(res: dict) -> dict:
    """Common ScoreResult from a pe_population_impact payload."""
    cur = res["currency"]
    return ScoreResult(
        model="pe-microsim",
        model_class="microsim",
        analysis_type="population policy reform",
        result_type="scenario",
        country=res["country"],
        reform=res["reform"],
        baseline=f"PolicyEngine baseline policy for {res['year']}",
        provenance=_provenance(
            model_id="pe-microsim",
            distribution="policyengine",
            data_vintage=res["dataset"],
            baseline=f"baseline policy for {res['year']}",
        ),
        horizon=f"annual {res['year']}",
        quantities={
            "revenue": ScoreQuantity(
                delta_bn=res["budgetary_impact_bn"],
                units=f"{cur} bn per year",
                unit_code=f"{cur}_BN",
                basis=res["budgetary_impact_basis"],
                time_basis=f"annual {res['year']}",
                price_basis="nominal survey-weighted annual amount",
                geography=res["country"],
                baseline_definition=f"PolicyEngine baseline policy for {res['year']}",
                uncertainty="not estimated in this result",
            ),
        },
        assumptions=[
            "static microsimulation: no behavioural or macro feedback",
            f"dataset {res['dataset']} ({res['n_households']} households)",
        ],
        caveats=["GDP/consumption/investment are out of scope for a "
                 "static microsim; only the budgetary impact is filled"],
        validation=["deterministic rule tests plus population contract tests"],
        distributional=ScoreDistribution(
            decile_impacts=res["decile_impacts"],
            winners=res["winners"],
            losers=res["losers"],
        ),
    ).model_dump(mode="json")


# ---------------------------------------------------------------------------
# OBR bridge: microsim static costing in, second-round effects out (issue #9)
# ---------------------------------------------------------------------------

# Declared virtual injection point for externally costed household reforms.
# The OBR adapter translates positive quarterly revenue costings into negative
# held add-factors on nominal HHDI, preserving the endogenous HHDI identity and
# its HHDI -> RHHDI -> CONS -> GDPM transmission chain.
OBR_BRIDGE_VAR = "HHDI_ADDFACTOR"

_OBR_CORP_TAX_MARKERS = ("corporation_tax", "corporate_tax")


def _obr_corp_tax_paths(reform: dict) -> list[str]:
    return [p for p in reform
            if any(m in p for m in _OBR_CORP_TAX_MARKERS)]


def obr_costing_to_shock(annual_budget_bn) -> list[float]:
    """Pure translation: annual static costings -> the OBR add-factor path.

    Takes the microsim's annual budgetary impacts (£bn per year, positive =
    the reform raises revenue) and returns the quarterly additive shock on
    ``OBR_BRIDGE_VAR`` (HHDI_ADDFACTOR, £m per quarter) that run_reform consumes:

    - Sign: positive means revenue raised. The OBR adapter applies the minus
      sign when it converts the costing into an HHDI held add-factor.
    - Units: £bn/year -> £m/quarter is * 1000 / 4.
    - Interpolation: flat within each (fiscal) year (deliberately crude and declared;
      the microsim only produces annual numbers).

    Pure arithmetic — no model imports — so it is unit-testable everywhere.
    """
    path: list[float] = []
    for bn in annual_budget_bn:
        quarterly_m = float(bn) * 1000.0 / 4.0
        path.extend([round(quarterly_m, 4)] * 4)
    return path


def _obr_fiscal_window(first_year: int, last_year: int) -> tuple[str, str]:
    """OBR quarters covered by PolicyEngine-UK fiscal years first..last.

    Fiscal year y runs April y to March y+1, i.e. yQ2..(y+1)Q1. Refuses a
    window that falls outside the OBR databank (2025Q1..2031Q1) before any
    microsim run is spent on it.
    """
    import pandas as pd

    start = pd.Period(f"{int(first_year)}Q2", freq="Q")
    end = pd.Period(f"{int(last_year) + 1}Q1", freq="Q")
    data_start = pd.Period(_OBR_START, freq="Q")
    data_end = pd.Period(_OBR_DATA_END, freq="Q")
    if start < data_start or end > data_end:
        raise ValueError(
            f"fiscal years {first_year}-{str(first_year + 1)[-2:]} to "
            f"{last_year}-{str(last_year + 1)[-2:]} need OBR quarters "
            f"{start}..{end}, outside the databank {_OBR_START}..{_OBR_DATA_END}. "
            f"start_year must be >= {data_start.year} and "
            f"start_year + years - 1 <= {data_end.year - 1}."
        )
    return str(start), str(end)


def obr_score_reform(
    reform: dict,
    start_year: int = 2026,
    years: int = 5,
    dataset: str | None = None,
) -> dict:
    """Score a PolicyEngine reform through the OBR emulator (issue #9).

    The OBR's own workflow: static costing in, second-round effects out.

    Pipeline:
      1. pe_population_impact(country="uk", reform=..., year=y) for each year
         in [start_year, start_year+years) -> annual budgetary_impact_bn path
         (needs the private UK microdata; set HUGGING_FACE_TOKEN).
      2. obr_costing_to_shock: annual £bn -> quarterly £m revenue costings, flat
         within each year (positive = revenue raised).
      3. run_reform(var="HHDI_ADDFACTOR", shock=[path]) converts the costing
         to a negative held HHDI add-factor and returns per-quarter GDP,
         consumption and investment deltas.

    What the translation assumes (be honest):
    - The costing enters as a held add-factor on nominal household disposable
      income (HHDI), where a household tax/benefit change first bites. Unlike
      the former direct HHDI shock, the declared injection point preserves the
      endogenous HHDI identity while propagating HHDI -> RHHDI -> CONS -> GDP.
    - Demand-side incidence only. Supply-side channels (participation,
      savings, capital) are the OG member's job — that division of labour is
      the point of the suite.
    - Corporation tax is not household-borne in the microsim, so a
      corporation-tax reform is refused here with a pointer to
      obr_shock(var="TCPRO", ...), the direct lever.

    UK only (the OBR is a UK model). Runtime: one microsim run per year in
    the window (~6s each after the first) plus two OBR solves.
    """
    reform = validate_reform(reform)
    corp = _obr_corp_tax_paths(reform)
    if corp:
        raise ValueError(
            "corporation tax is not household-borne in the microsim, so the "
            "static-costing bridge cannot carry it (paths: "
            f"{', '.join(corp)}). Use the direct lever instead: "
            "obr_shock(var='TCPRO', shock=<rate change in decimal>)."
        )
    years = int(years)
    if years < 1:
        raise ValueError(f"years must be >= 1, got {years}")
    window = list(range(int(start_year), int(start_year) + years))
    # PolicyEngine-UK year y is FISCAL year y-(y+1): policyengine_uk's
    # convert_to_fiscal_year_parameters samples every parameter at 30 April
    # of y (policyengine_uk/utils/parameters.py, pinned 2.151.0). So year
    # 2026's costing covers 2026Q2..2027Q1, and the add-factor path must sit
    # on those quarters, not on calendar 2026 (issue #201).
    start, end = _obr_fiscal_window(window[0], window[-1])
    run_reform = _import_obr()

    # Stage timings ship with the result (#243): the hosted default-window
    # job outran its 600s check from 31 Oct, and only the result can say
    # whether the microsim costing or the OBR solve is the slow part.
    t_start = time.perf_counter()
    costings = []
    costing_seconds = []
    for y in window:
        t = time.perf_counter()
        costings.append(
            pe_population_impact(
                country="uk", reform=reform, year=y, dataset=dataset
            )
        )
        costing_seconds.append(round(time.perf_counter() - t, 1))
    annual_bn = [c["budgetary_impact_bn"] for c in costings]
    shock_path = obr_costing_to_shock(annual_bn)

    name = f"PE static costing via {OBR_BRIDGE_VAR}: {reform}"
    t_solve = time.perf_counter()
    df = run_reform(
        name=name,
        var=OBR_BRIDGE_VAR,
        shock=shock_path,
        start=start,
        end=end,
        investment_closure=False,
    )
    solve_seconds = round(time.perf_counter() - t_solve, 1)
    rows = _obr_result_rows(df)
    shocked = rows[: len(shock_path)]
    cumulative_gdp_bn = round(sum(r["delta_gdp_bn"] for r in shocked), 3)
    peak = max(rows, key=lambda r: abs(r["pct_gdp"]))
    mean_costing_bn = round(sum(annual_bn) / len(annual_bn), 3)

    caveats = [
        "static costing enters through the declared HHDI_ADDFACTOR path "
        "(positive revenue is converted to a negative held HHDI add-factor)",
        "demand-side incidence only; supply-side channels belong to the "
        "OG member",
        "annual costings are PolicyEngine-UK fiscal years (April-March) "
        "and are applied flat across that fiscal year's four quarters "
        f"({start}..{end})",
        "corporation-tax reforms are out of scope (direct TCPRO lever via "
        "obr_shock)",
    ]
    # The solver warning is a caveat about the numbers themselves, so it goes
    # in the list a caller is most likely to read, not only in the block a
    # caller has to know to look for.
    solver_diagnostics = _obr_solver_diagnostics(df)
    if solver_diagnostics and solver_diagnostics.get("warning"):
        caveats.append(solver_diagnostics["warning"])
    if (getattr(df, "attrs", {}) or {}).get("import_response"):
        caveats.append(
            "imports respond to demand, so about a quarter of the change in "
            "consumption falls on imports and not on UK output; the split "
            "rests on an assumed elasticity of 1 for goods imports"
        )
    out = {
        "model": "OBR emulator via PolicyEngine static costing",
        "country": "uk",
        "reform": dict(reform),
        "start_year": int(start_year),
        "years": years,
        "window": {"start": start, "end": end},
        "bridge_variable": OBR_BRIDGE_VAR,
        "annual_costings_bn": [
            {"year": y, "fiscal_year": f"{y}-{(y + 1) % 100:02d}",
             "budgetary_impact_bn": bn}
            for y, bn in zip(window, annual_bn)
        ],
        "quarterly_shock_path_m": shock_path,
        "borrowing": _obr_borrowing_note(df),
        "solver": solver_diagnostics,
        "results": rows,
        "cumulative_delta_gdp_bn_over_shock_periods": cumulative_gdp_bn,
        "timing_seconds": {
            "static_costing_by_year": dict(zip(map(str, window), costing_seconds)),
            "obr_solve": solve_seconds,
            "total": round(time.perf_counter() - t_start, 1),
        },
        "peak_pct_gdp": peak["pct_gdp"],
        "peak_period": peak["period"],
        "caveats": caveats,
    }
    out["score"] = ScoreResult(
        model="obr-macro",
        model_class="semi-structural",
        analysis_type="translated fiscal scenario",
        result_type="scenario",
        country="uk",
        reform=dict(reform),
        baseline="OBR Economic and Fiscal Outlook, October 2026",
        provenance=_provenance(
            model_id="obr-macro",
            distribution="obr-macro-model",
            data_vintage="October 2026 EFO",
            baseline="October 2026 EFO anchored baseline",
        ),
        horizon=f"quarterly window {start}..{end}",
        quantities={
            "gdp": ScoreQuantity(
                delta_bn=cumulative_gdp_bn,
                units="GBP bn, cumulative over the shocked quarters",
                unit_code="GBP_BN",
                basis="GDPM delta vs baseline, OBR emulator solve",
                time_basis=f"cumulative quarterly {start}..{end}",
                price_basis="real",
                geography="uk",
                baseline_definition="October 2026 EFO anchored baseline",
                uncertainty="not estimated",
            ),
            "consumption": ScoreQuantity(
                delta_bn=round(
                    sum(r["delta_cons_m"] for r in shocked) / 1000.0, 3
                ),
                units="GBP bn, cumulative over the shocked quarters",
                unit_code="GBP_BN",
                basis="CONS delta vs baseline, OBR emulator solve",
                time_basis=f"cumulative quarterly {start}..{end}",
                price_basis="real",
                geography="uk",
                baseline_definition="October 2026 EFO anchored baseline",
                uncertainty="not estimated",
            ),
            "investment": ScoreQuantity(
                delta_bn=round(
                    sum(r["delta_if_m"] for r in shocked) / 1000.0, 3
                ),
                units="GBP bn, cumulative over the shocked quarters",
                unit_code="GBP_BN",
                basis="IF delta vs baseline, OBR emulator solve",
                time_basis=f"cumulative quarterly {start}..{end}",
                price_basis="real",
                geography="uk",
                baseline_definition="October 2026 EFO anchored baseline",
                uncertainty="not estimated",
            ),
            "revenue": ScoreQuantity(
                delta_bn=mean_costing_bn,
                units="GBP bn per year, mean over the window",
                unit_code="GBP_BN",
                basis="PolicyEngine static costing (the bridge INPUT, not "
                      "an emulator output)",
                time_basis=f"mean annual {window[0]}..{window[-1]}",
                price_basis="nominal",
                geography="uk",
                baseline_definition="PolicyEngine baseline policy in each year",
                uncertainty="not estimated",
            ),
        },
        assumptions=[
            "microsim static costing injected as an HHDI add path "
            "(demand-side incidence)",
            "flat quarterly interpolation within each fiscal year "
            "(PolicyEngine-UK year y = April y to March y+1)",
        ],
        caveats=caveats,
        validation=[
            "selected OBR emulator scenarios are regression-tested against fixtures"
        ],
    ).model_dump(mode="json")
    return out


# ---------------------------------------------------------------------------
# Dynamic scoring: OG-UK EconomicAssumptions overlay on the microsim (#11)
# ---------------------------------------------------------------------------

def _check_overlay_collision(reform: dict) -> None:
    """Refuse user reforms under gov.economic_assumptions.* in dynamic runs.

    Empirical finding (2026-07-20, production engine): uprating-parameter
    overrides there are DEAD in population runs — the per-year datasets are
    pre-uprated at build time, so such a reform silently does nothing (two
    index-override calls returned exactly zero everywhere; see
    assumptions.py). A dynamic score must never carry a silently inert
    piece of reform, so it is refused here. The overlay itself no longer
    touches parameters at all — it scales the reform simulation's
    employment-income inputs directly — so this guard is about honesty,
    not merge collisions.
    """
    from policyengine_macro.assumptions import OVERLAY_PARAM_PREFIX

    hit = [p for p in reform if p.startswith(OVERLAY_PARAM_PREFIX)]
    if hit:
        raise ValueError(
            "dynamic scoring refuses user overrides under "
            "gov.economic_assumptions.*: the overlay already carries the "
            "macro model's economic assumptions, so a user override would "
            "double-drive the same channel — and for input-uprating index "
            "paths (e.g. indices.obr.average_earnings) such overrides are "
            "additionally inert in population runs, because the per-year "
            "microdata are pre-uprated at dataset build time (verified "
            "2026-07-20). Some paths in this namespace ARE consulted at "
            "simulation time; apply those in a STATIC population run if "
            f"intended. (paths: {', '.join(hit)})"
        )


def dynamic_population_reform_impact(
    country: str = "uk",
    reform: dict | None = None,
    year: int = 2026,
    dataset: str | None = None,
    max_iter: int = OG_DEFAULT_MAX_ITER,
    baseline_cache: bool = True,
    og_payload: dict | None = None,
) -> dict:
    """Dynamic population score: OG-UK macro overlay on the microsim (#11).

    Pipeline:
      1. og_score_reform (baseline steady state cached in-process) —
         long-run wage and labour-supply changes under the reform;
      2. EconomicAssumptions.from_og_result — reform/baseline factors;
      3. the earnings factor becomes DIRECT INPUT SCALING of the reform
         simulation's employment-income arrays, attached through the
         engine's Dynamic(simulation_modifier=...) hook (parameter
         overrides on the uprating indices are dead in population runs:
         the per-year microdata are pre-uprated at build time — see
         assumptions.py for the empirical evidence);
      4. one pe_population_impact run: user reform as policy + the scaling
         modifier on the reform side only, against the stock baseline
         (cached; NEVER modified — the structural once-and-reform-side-only
         guarantee).

    Double-counting rule: the overlay carries only the reform/baseline
    RATIO from the macro model; the stock baseline already embeds the OBR
    forecast the OG baseline is calibrated to, so the static effect is
    never counted twice — a null macro result attaches no modifier and
    reduces this exactly to the static score.

    UK only (OG-UK is UK-only). Runtime: two OG steady-state solves
    (baseline cached; tens of minutes, not formally timed) plus one microsim run.
    """
    from policyengine_macro.assumptions import (
        SCALED_INPUT_VARIABLES, EconomicAssumptions,
    )

    country = _validate_country(country)
    if country != "uk":
        raise ValueError(
            "dynamic scoring is UK-only (OG-UK is a UK model); country "
            "must be 'uk'"
        )
    reform = validate_reform(reform)
    _check_overlay_collision(reform)

    # TWO-ENVIRONMENT REALITY (until PSLmodels/OG-UK#68): oguk pins
    # policyengine-uk==2.88.0, and importing the current policyengine
    # wrapper alongside it raises a mixed-computation-mode error — the OG
    # solve and the population microsim cannot share one process today.
    # ``og_payload`` accepts a pre-computed og_score_reform result (run in
    # the OG environment: `pe-macro og-score --json`), so the pipeline is
    # runnable NOW as an explicit two-step rather than an impossible
    # single-process import.
    if og_payload is not None:
        required = {"baseline_steady_state_model_units",
                    "reform_steady_state_model_units", "start_year"}
        missing = required - set(og_payload)
        if missing:
            raise ValueError(
                f"og_payload missing required keys: {sorted(missing)} — "
                "pass the unmodified JSON output of `pe-macro og-score`"
            )
        if og_payload.get("reform") != reform:
            raise ValueError(
                "og_payload was produced for a different reform than the "
                "one being scored (payload reform "
                f"{og_payload.get('reform')!r} vs {reform!r}); refusing to "
                "mix them"
            )
        if int(og_payload["start_year"]) != int(year):
            raise ValueError(
                f"og_payload start_year {og_payload['start_year']} does not "
                f"match the requested year {year}"
            )
        og = og_payload
    else:
        try:
            og = og_score_reform(
                reform=reform, start_year=year, max_iter=max_iter,
                baseline_cache=baseline_cache,
            )
        except (ImportError, ValueError) as e:
            if isinstance(e, ValueError) and (
                "computation mode" not in str(e).lower()
            ):
                raise  # an unrelated ValueError, not the mixed-mode import clash
            raise RuntimeError(
                "dynamic scoring needs an OG-UK solve, and oguk is not "
                "usable in this process (on the hosted server it is deliberately "
                "excluded: a solve cannot fit the request timeout; locally "
                "it needs its own environment until PSLmodels/OG-UK#68 — "
                "oguk pins policyengine-uk==2.88.0, which cannot share a "
                "process with the current policyengine wrapper). Run the "
                "two-step: in an OG env, `pe-macro og-score --reform '...' "
                "--json > og.json`; then here, `pe-macro dynamic-score "
                f"--reform '...' --og-payload og.json`. (underlying: {e})"
            ) from e
    ea = EconomicAssumptions.from_og_result(og)
    modifier = ea.input_scaling_modifier()

    micro = pe_population_impact(
        country="uk", reform=reform, year=year, dataset=dataset,
        reform_modifier=modifier,
    )

    assumptions = ea.assumption_strings()
    caveats = ea.caveat_strings() + [
        "corporation-tax incidence stops at the OG model's boundary: any "
        "wage effect it implies flows through the overlay, but the "
        "microsim itself still treats corporation tax as not "
        "household-borne",
    ]
    out = {
        "model": "OG-UK overlay + PolicyEngine population microsimulation",
        "country": "uk",
        "year": int(year),
        "reform": dict(reform),
        "economic_assumptions": ea.model_dump(),
        "application": {
            "method": "input-scaling",
            "variables_tried": list(SCALED_INPUT_VARIABLES),
            "earnings_factor": ea.earnings_factor,
            "applied": modifier is not None,
        },
        "og": og,
        "microsim": micro,
        "assumptions": assumptions,
        "caveats": caveats,
    }
    # The embedded microsim payload was produced WITH the overlay attached;
    # its own nested `score` block, generated by the static scorer, would
    # carry a "static microsimulation: no behavioural or macro feedback"
    # basis that contradicts this dynamic result. The outer ScoreResult
    # below is authoritative — drop the nested one rather than shipping two
    # scores that disagree about what was run.
    micro = dict(micro)
    micro.pop("score", None)
    out["microsim"] = micro
    out["score"] = ScoreResult(
        model="og+microsim",
        model_class="olg-ge overlay on microsim",
        analysis_type="experimental steady-state earnings overlay",
        result_type="illustration",
        country="uk",
        reform=dict(reform),
        baseline=(
            f"PolicyEngine baseline policy for {year}, with OG-UK steady-state "
            "reform-to-baseline earnings feedback"
        ),
        provenance=_provenance(
            model_id="og+microsim",
            distribution="policyengine-macro",
            data_vintage=(
                f"PolicyEngine dataset {micro.get('dataset', dataset or 'default')}; "
                "OG-UK packaged calibration inputs"
            ),
            baseline=f"baseline policy for {year} and OG-UK steady state",
        ),
        horizon=f"annual {year} under long-run steady-state assumptions",
        quantities={
            "revenue": ScoreQuantity(
                delta_bn=micro["budgetary_impact_bn"],
                units=f"{micro['currency']} bn per year",
                unit_code=f"{micro['currency']}_BN",
                basis=(
                    f"{micro['budgetary_impact_basis']}, under the OG-UK "
                    "earnings overlay"
                ),
                time_basis=(
                    f"annual {year}, applying a long-run steady-state wage "
                    "ratio from the first year"
                ),
                price_basis="nominal microsimulation result with real wage ratio overlay",
                geography="uk",
                baseline_definition=f"PolicyEngine baseline policy for {year}",
                uncertainty="not estimated; experimental overlay",
            ),
        },
        assumptions=assumptions,
        caveats=caveats,
        validation=[
            "input-scaling mechanism empirically gated; economic overlay remains experimental"
        ],
        distributional=ScoreDistribution(
            decile_impacts=micro["decile_impacts"],
            winners=micro["winners"],
            losers=micro["losers"],
        ),
    ).model_dump(mode="json")
    return out


# ---------------------------------------------------------------------------
# Macro -> micro shock incidence: who bears a macro shock, at household
# resolution. NOT reform scoring — there is still no reform bridge for
# FRB/US or HANK (SCORE_MODELS_WITHOUT_REFORM_BRIDGE stands). These tools
# answer the opposite question: given a raw macro shock, what do its
# labour-market (or price) deviations do to household incomes and the
# government balance through the automatic stabilizers?
# ---------------------------------------------------------------------------

# The real labour-market series the FRB/US incidence overlay is built on.
FRBUS_INCIDENCE_VARIABLES = ("pl", "lhp", "leh")


def _incidence_score_block(
    *,
    model_id: str,
    model_class: str,
    analysis_type: str,
    country: str,
    year: int,
    reform: dict,
    micro: dict,
    assumptions: list[str],
    caveats: list[str],
    baseline: str,
    data_vintage: str,
    horizon: str,
    basis_suffix: str,
) -> dict:
    """Common ScoreResult for the shock-incidence tools (illustrations)."""
    return ScoreResult(
        model=model_id,
        model_class=model_class,
        analysis_type=analysis_type,
        result_type="illustration",
        country=country,
        reform=reform,
        baseline=baseline,
        provenance=_provenance(
            model_id=model_id,
            distribution="policyengine-macro",
            data_vintage=data_vintage,
            baseline=baseline,
        ),
        horizon=horizon,
        quantities={
            "revenue": ScoreQuantity(
                delta_bn=micro["budgetary_impact_bn"],
                units=f"{micro['currency']} bn per year",
                unit_code=f"{micro['currency']}_BN",
                basis=f"{micro['budgetary_impact_basis']}, {basis_suffix}",
                time_basis=f"annual {year}",
                price_basis=(
                    "nominal microsimulation result with real "
                    "macro-deviation overlay"
                ),
                geography=country,
                baseline_definition=(
                    f"PolicyEngine baseline policy for {year}"
                ),
                uncertainty="not estimated; experimental incidence overlay",
            ),
        },
        assumptions=assumptions,
        caveats=caveats,
        validation=[
            "input-scaling mechanism empirically gated; the shock-incidence "
            "overlay itself is experimental"
        ],
        distributional=ScoreDistribution(
            decile_impacts=micro["decile_impacts"],
            winners=micro["winners"],
            losers=micro["losers"],
        ),
    ).model_dump(mode="json")


def frbus_shock_incidence(
    var: str,
    shock: float,
    year: int = 2027,
    start: str = FRBUS_DEFAULT_START,
    periods: int = 1,
    horizon: int = FRBUS_DEFAULT_HORIZON,
    policy_rule: str = "inertial_taylor",
    income_concept: str = "wage_bill",
    dataset: str | None = None,
    frbus_payload: dict | None = None,
) -> dict:
    """Household-level incidence of a FRB/US shock (experimental).

    ``frbus_payload`` accepts a pre-computed frbus_shock result (run with
    ``variables=["pl", "lhp", "leh"]``) so the FRB/US solve and the microsim
    can run in separate processes — the combined process peaks well past
    small-machine memory (observed: an 8GB host jetsam-kills it), the same
    two-step reality as ``og_payload`` in dynamic scoring. The payload's
    var/shock must match the arguments; mixing is refused. When a payload
    is given, ``start``/``periods``/``horizon``/``policy_rule`` are ignored
    — the payload's own solve parameters govern the shock, not these
    arguments.

    Pipeline:
      1. frbus_shock with the real labour-market series requested
         (pl compensation per hour, lhp hours, leh employment — all
         % deviations from baseline);
      2. EconomicAssumptions.from_frbus_result — the annual mean of the
         ``year`` quarters becomes a pre-tax earnings factor
         (income_concept: 'wage_bill' = pl+lhp, 'wage' = pl alone);
      3. the factor scales the US population microsimulation's
         employment-income inputs (reform-free: policy is identical on
         both sides), so the deciles/winners/losers and the budget change
         are the shock's incidence THROUGH THE AUTOMATIC STABILIZERS —
         a negative earnings shock reduces tax revenue and raises
         means-tested benefits.

    NOT reform scoring: FRB/US still has no PolicyEngine-reform bridge
    (score_reform keeps refusing model='frbus'). Uniform scaling
    understates the concentration of real incidence in job losers; the
    caveats say so. US only. Runtime: one FRB/US solve (~seconds) plus
    one microsim run (~tens of seconds warm; first-ever call downloads
    microdata).
    """
    from policyengine_macro.assumptions import (
        SCALED_INPUT_VARIABLES, EconomicAssumptions,
    )

    if frbus_payload is not None:
        got = (frbus_payload.get("var"), frbus_payload.get("shock"))
        if got != (var, float(shock)):
            raise ValueError(
                f"frbus_payload was produced for {got[0]!r} shock {got[1]!r}, "
                f"not for {var!r} shock {shock!r}; refusing to mix them — "
                "pass the unmodified output of frbus_shock run with "
                "variables=['pl', 'lhp', 'leh']"
            )
        payload = frbus_payload
    else:
        # The overlay needs all four quarters of `year` inside the solve
        # window; check that before paying for the solve, not after.
        first = _frbus_period(start, argument="start")
        last = first + int(horizon) - 1
        if not (first <= _frbus_period(f"{int(year)}Q1", argument="year")
                and _frbus_period(f"{int(year)}Q4", argument="year") <= last):
            raise ValueError(
                f"the incidence year {year} needs {year}Q1..{year}Q4 inside "
                f"the FRB/US window {first}..{last} (start={start!r}, "
                f"horizon={horizon}); move start or lengthen horizon"
            )
        payload = frbus_shock(
            var=var, shock=shock, start=start, periods=periods,
            horizon=horizon, policy_rule=policy_rule,
            variables=list(FRBUS_INCIDENCE_VARIABLES),
        )
    ea = EconomicAssumptions.from_frbus_result(
        payload, year=year, income_concept=income_concept,
    )
    modifier = ea.input_scaling_modifier()
    micro = _pe_population_incidence(
        country="us", year=year, dataset=dataset, modifier=modifier,
        label=f"FRB/US {var} {shock:+g} earnings incidence ({year})",
    )

    assumptions = ea.assumption_strings()
    caveats = ea.caveat_strings() + [
        "automatic-stabilizer incidence of a raw macro shock, not a reform "
        "score: FRB/US has no PolicyEngine-reform bridge, and policy is "
        "identical on both sides of this comparison",
    ]
    if modifier is not None:
        caveats.append(US_EARNINGS_OVERLAY_CAVEAT)
    out = {
        "model": "FRB/US shock + PolicyEngine population microsimulation",
        "country": "us",
        "year": int(year),
        "income_concept": income_concept,
        "frbus": payload,
        "economic_assumptions": ea.model_dump(),
        "application": {
            "method": "input-scaling",
            "variables_tried": list(SCALED_INPUT_VARIABLES),
            "earnings_factor": ea.earnings_factor,
            "applied": modifier is not None,
        },
        "microsim": micro,
        "assumptions": assumptions,
        "caveats": caveats,
    }
    out["score"] = _incidence_score_block(
        model_id="frbus+microsim",
        model_class="semi-structural overlay on microsim",
        analysis_type="shock incidence (experimental)",
        country="us",
        year=year,
        reform={},
        micro=micro,
        assumptions=assumptions,
        caveats=caveats,
        baseline=(
            f"PolicyEngine baseline policy for {year}, with FRB/US "
            f"{var} {shock:+g} labour-market deviations applied as a "
            "pre-tax earnings overlay"
        ),
        data_vintage=(
            f"PolicyEngine dataset {micro.get('dataset', dataset or 'default')}; "
            "FRB/US October 2026 LONGBASE"
        ),
        horizon=f"annual {year}, transition-quarter average deviations",
        basis_suffix=(
            "from the macro shock through the automatic stabilizers "
            "(no reform)"
        ),
    )
    return out


def hank_shock_incidence(
    kind: str,
    size: float,
    year: int = 2026,
    persistence: float | None = None,
    horizon: int = HANK_DEFAULT_HORIZON,
    variant: str = "two_asset",
    income_concept: str = "wage_bill",
    start_year: int = 2026,
    dataset: str | None = None,
    hank_payload: dict | None = None,
) -> dict:
    """Household-level incidence of a US HANK shock (experimental).

    ``hank_payload`` accepts a pre-computed hank_shock result so the HANK
    solve and the microsim can run in separate processes on
    memory-constrained machines (same two-step escape hatch as
    ``frbus_payload`` / ``og_payload``). The payload's kind/size must match
    the arguments; mixing is refused. When a payload is given,
    ``persistence``/``horizon``/``variant`` are ignored — the payload's own
    solve parameters govern the shock, not these arguments.

    Same pattern as frbus_shock_incidence: hank_shock (which surfaces the
    pre-tax real wage w and labor N IRFs, % deviations from steady state)
    -> EconomicAssumptions.from_hank_result (annual mean over ``year``'s
    quarters; HANK quarters are offsets from the shock start, which
    ``start_year`` maps to that calendar year's Q1) -> a pre-tax earnings
    factor scaling the US microsim's employment-income inputs, plus the
    model's own financing: the change in its flat labour tax rate (``tax``,
    pp), added to the tax rate on all wages (macro #214).

    The result is the shock's incidence through the automatic stabilizers
    and that tax, around the model's CALIBRATED steady state — HANK is a
    stylized model, not a forecaster, and it still has no PolicyEngine-reform bridge
    (score_reform keeps refusing model='hank'). US only.
    """
    from policyengine_macro.assumptions import (
        SCALED_INPUT_VARIABLES, EconomicAssumptions,
    )

    if hank_payload is not None:
        got = (hank_payload.get("kind"), hank_payload.get("size"))
        if got != (kind, float(size)):
            raise ValueError(
                f"hank_payload was produced for kind {got[0]!r} size "
                f"{got[1]!r}, not for {kind!r} size {size!r}; refusing to "
                "mix them — pass the unmodified output of hank_shock"
            )
        payload = hank_payload
    else:
        # Same window rule as from_hank_result, checked before the solve.
        offset = 4 * (int(year) - int(start_year))
        if offset < 0 or int(horizon) < offset + 4:
            raise ValueError(
                f"the incidence year {year} is quarter offsets "
                f"{offset}..{offset + 3} from the shock start "
                f"({start_year}Q1); "
                + ("year must be >= start_year" if offset < 0 else
                   f"horizon must be >= {offset + 4}, got {horizon}")
            )
        payload = hank_shock(
            kind=kind, size=size, persistence=persistence, horizon=horizon,
            variant=variant,
        )
    ea = EconomicAssumptions.from_hank_result(
        payload, year=year, income_concept=income_concept,
        start_year=start_year,
    )
    modifier = ea.input_scaling_modifier()
    micro = _pe_population_incidence(
        country="us", year=year, dataset=dataset, modifier=modifier,
        label=f"HANK {kind} {size:+g} earnings incidence ({year})",
        labour_tax_change_pp=ea.labour_tax_rate_change_pp,
    )

    assumptions = ea.assumption_strings()
    caveats = ea.caveat_strings() + [
        "incidence of a stylized macro shock, not a reform score: HANK has "
        "no PolicyEngine-reform bridge"
        + (". The two sides differ in earnings and in the model's labour-tax "
           "change; all other policy is identical"
           if ea.labour_tax_rate_change_pp else
           ", and policy is identical on both sides of this comparison"),
    ]
    if modifier is not None:
        caveats.append(US_EARNINGS_OVERLAY_CAVEAT)
    if ea.labour_tax_rate_change_pp:
        caveats.append(US_LABOUR_TAX_CAVEAT)
    if kind == "fiscal_spending":
        caveats.append(
            "the budget change covers taxes and benefits only: it includes "
            "the labour tax that pays for the spending, but not the cost of "
            "the spending itself"
        )
    out = {
        "model": "US HANK shock + PolicyEngine population microsimulation",
        "country": "us",
        "year": int(year),
        "income_concept": income_concept,
        "start_year": int(start_year),
        "hank": payload,
        "economic_assumptions": ea.model_dump(),
        "application": {
            "method": "input-scaling",
            "variables_tried": list(SCALED_INPUT_VARIABLES),
            "earnings_factor": ea.earnings_factor,
            "applied": modifier is not None or bool(
                ea.labour_tax_rate_change_pp
            ),
            # The model's financing of the shock (#214): annual mean of the
            # labour tax rate's pp deviation over the incidence year, applied
            # to all wages. None (nothing applied) without a tax path.
            "labour_tax_rate_change_pp": ea.labour_tax_rate_change_pp,
            "labour_tax_parameter": (
                US_FLAT_WAGE_TAX_PARAMETER if ea.labour_tax_rate_change_pp
                else None
            ),
        },
        "microsim": micro,
        "assumptions": assumptions,
        "caveats": caveats,
    }
    out["score"] = _incidence_score_block(
        model_id="hank+microsim",
        model_class="hank overlay on microsim",
        analysis_type="shock incidence (experimental)",
        country="us",
        year=year,
        reform={},
        micro=micro,
        assumptions=assumptions,
        caveats=caveats,
        baseline=(
            f"PolicyEngine baseline policy for {year}, with US HANK "
            f"{kind} {size:+g} wage/labor deviations applied as a "
            "pre-tax earnings overlay"
            + (" and the model's labour-tax change added to the tax on wages"
               if ea.labour_tax_rate_change_pp else "")
        ),
        data_vintage=(
            f"PolicyEngine dataset {micro.get('dataset', dataset or 'default')}; "
            "Auclert-Bardóczy-Rognlie-Straub (2021) calibration"
        ),
        horizon=f"annual {year}, transition-quarter average deviations",
        basis_suffix=(
            "from the macro shock through the automatic stabilizers"
            + (" and the model's labour-tax financing"
               if ea.labour_tax_rate_change_pp else "")
            + " (no reform)"
        ),
    )
    return out


# The SHORT curated list of UK parameters that CPI inflation uprates by
# statute: working-age benefit and Child Benefit rates are uprated each
# April by the previous September's CPI (Social Security Administration Act
# 1992 s.150, as amended; annual Benefits Up-rating Orders). Deliberately
# EXCLUDED, and stated in caveats: the state pension (triple lock — highest
# of CPI, earnings, 2.5%, not a pure CPI link), income tax and NI
# thresholds (frozen by statute through the current freeze), Local Housing
# Allowance rates (frozen/periodically reset), and the benefit cap (not
# routinely uprated). Paths must resolve through pe.uk.model.get_parameter;
# svar_inflation_incidence errors clearly on any that do not.
SVAR_CPI_UPRATED_PARAMETERS = [
    {
        "path": "gov.dwp.universal_credit.standard_allowance.amount.SINGLE_OLD",
        "description": "Universal Credit standard allowance, single 25+",
        "unit": "GBP per month",
    },
    {
        "path": "gov.dwp.universal_credit.standard_allowance.amount.COUPLE_OLD",
        "description": "Universal Credit standard allowance, couple 25+",
        "unit": "GBP per month",
    },
    {
        "path": "gov.dwp.universal_credit.elements.child.amount",
        "description": "Universal Credit child element",
        "unit": "GBP per month",
    },
    {
        "path": "gov.hmrc.child_benefit.amount.eldest",
        "description": "Child Benefit, eldest or only child",
        "unit": "GBP per week",
    },
    {
        "path": "gov.hmrc.child_benefit.amount.additional",
        "description": "Child Benefit, additional children",
        "unit": "GBP per week",
    },
]

_SVAR_INCIDENCE_REFERENCES = ("obr", "target")


def _obr_efo_cpi_annual(year: int) -> float:
    """Annual mean of the OBR EFO YoY CPI inflation path (CPIGR) for a year.

    Reads the October 2026 EFO economy tables packaged with the obr_macro
    distribution. Raises with the reference='target' fallback named when the
    package or the year is unavailable.
    """
    try:
        from obr_macro import load_obr_data
    except ImportError as e:
        raise ImportError(
            "reference='obr' needs the obr_macro package for the EFO CPI "
            f"path ({e}). Install it with: pip install "
            "git+https://github.com/PolicyEngine/obr-macroeconomic-model — "
            "or use reference='target' (a flat 2.0% path)."
        ) from e
    import pandas as pd

    series = load_obr_data()["CPIGR"].dropna()
    quarters = [pd.Period(f"{year}Q{q}") for q in (1, 2, 3, 4)]
    missing = [str(q) for q in quarters if q not in series.index]
    if missing:
        raise ValueError(
            f"the packaged OBR EFO CPI path does not cover {missing} "
            f"(available {series.index[0]}-{series.index[-1]}); use a year "
            "inside that window or reference='target'."
        )
    return float(sum(float(series.loc[q]) for q in quarters) / 4.0)


def svar_inflation_incidence(
    year: int = 2027,
    horizons: int = 12,
    draws: int = _SVAR_DEFAULT_DRAWS,
    reference: str = "obr",
    dataset: str | None = None,
) -> dict:
    """Household incidence of the SVAR-vs-reference CPI gap via uprating.

    A price-side mechanism, unlike the earnings-overlay incidence tools:
    if the UK SVAR's median CPI inflation for ``year`` runs above (below)
    the reference path, the statutory CPI uprating of working-age benefits
    the following April is higher (lower). This tool builds that as a REAL
    PolicyEngine reform — each parameter in SVAR_CPI_UPRATED_PARAMETERS is
    scaled by (1 + gap/100) from 6 April ``year+1`` against its baseline
    value in force then — and scores it with the UK population microsim
    for ``year+1``.

    ``reference``: 'obr' (default) compares against the October 2026 EFO CPI
    path packaged with obr_macro; 'target' against a flat 2.0%. The gap is
    an annual-average approximation of the statutory September-CPI
    reference month (stated in caveats).

    Deliberately NOT covered (see SVAR_CPI_UPRATED_PARAMETERS): the state
    pension triple lock, frozen tax/NI thresholds, LHA, the benefit cap.
    Runtime: svar_forecast takes seconds (cached
    in-process, like forecast_uk on the hosted server) plus one microsim
    run. UK only.
    """
    year = int(year)
    if reference not in _SVAR_INCIDENCE_REFERENCES:
        raise ValueError(
            f"reference must be one of {_SVAR_INCIDENCE_REFERENCES}, got "
            f"{reference!r}: 'obr' is the October 2026 EFO CPI path, "
            "'target' a flat 2.0%."
        )

    fc = svar_forecast(horizons=horizons, draws=draws)
    quarters = [f"{year}Q{q}" for q in (1, 2, 3, 4)]
    cpi_rows = {r["quarter"]: r for r in fc["cpi_inflation_yoy"]}
    absent = [q for q in quarters if q not in cpi_rows]
    if absent:
        origin_year, origin_q = fc["forecast_origin"].split("Q")
        needed = (year - int(origin_year)) * 4 + (4 - int(origin_q))
        raise ValueError(
            f"the SVAR forecast (origin {fc['forecast_origin']}, horizons="
            f"{horizons}) does not cover {absent}; re-run with horizons>="
            f"{needed} (max {_SVAR_MAX_HORIZONS})."
        )
    svar_cpi = sum(float(cpi_rows[q]["median"]) for q in quarters) / 4.0

    if reference == "obr":
        ref_cpi = _obr_efo_cpi_annual(year)
        ref_desc = ("OBR October 2026 EFO CPI inflation path (CPIGR, annual "
                    f"mean of the {year} quarters)")
    else:
        ref_cpi = 2.0
        ref_desc = "flat 2.0% inflation target"
    gap_pp = svar_cpi - ref_cpi

    pe = _import_pe()
    from datetime import date

    if getattr(pe, "uk", None) is None or pe.uk.model is None:
        raise RuntimeError(
            "policyengine imported without its UK country model; install "
            "policyengine[models] to resolve the uprated parameters."
        )
    apply_date = f"{year + 1}-04-06"
    factor = 1.0 + gap_pp / 100.0
    reform: dict[str, dict] = {}
    parameters = []
    for entry in SVAR_CPI_UPRATED_PARAMETERS:
        path = entry["path"]
        try:
            param = pe.uk.model.get_parameter(path)
        except Exception as e:
            raise ValueError(
                f"could not resolve the curated uprating parameter {path!r} "
                f"in the policyengine-uk parameter tree ({type(e).__name__}: "
                f"{e}). The curated list (SVAR_CPI_UPRATED_PARAMETERS) has "
                "gone stale against upstream — fix the list; refusing to "
                "skip it silently."
            ) from e
        baseline_value = _pe_value_at(param, date(year + 1, 4, 6))
        if baseline_value is None:
            raise ValueError(
                f"the parameter {path!r} has no value in force on "
                f"{apply_date}; cannot build the uprating counterfactual."
            )
        baseline_value = float(baseline_value)
        new_value = baseline_value * factor
        reform[path] = {apply_date: new_value}
        parameters.append({
            **entry,
            "baseline_value": round(baseline_value, 6),
            "counterfactual_value": round(new_value, 6),
        })

    micro = pe_population_impact(
        country="uk", reform=reform, year=year + 1, dataset=dataset,
    )
    # One authoritative score: drop the nested static-microsim score block,
    # as dynamic_population_reform_impact does.
    micro = dict(micro)
    micro.pop("score", None)

    budget_bn = micro["budgetary_impact_bn"]
    assumptions = [
        f"CPI gap: SVAR median YoY CPI for {year} "
        f"({svar_cpi:+.2f}%) minus the reference ({ref_desc}: "
        f"{ref_cpi:+.2f}%) = {gap_pp:+.2f}pp",
        "statutory pass-through: working-age benefit and Child Benefit "
        "rates are CPI-uprated each April (SSAA 1992 s.150 as amended), so "
        f"the gap scales each curated parameter's {apply_date} baseline "
        f"value by {factor:.5f}",
        "annual-average approximation: the statute references September "
        "CPI, this tool the annual mean of the year's four quarters",
    ]
    caveats = [
        "NOT included: the state pension (triple lock, not a pure CPI "
        "link), income tax and NI thresholds (frozen by statute), Local "
        "Housing Allowance, and the benefit cap — the true fiscal "
        "sensitivity to inflation is larger than this curated slice",
        "SVAR median only: the forecast's 68/90% bands are reported in the "
        "embedded svar block but not propagated to the costing",
        "price side only: no earnings or debt-interest channel is applied",
    ]
    out = {
        "model": "UK SVAR CPI gap + PolicyEngine population microsimulation",
        "country": "uk",
        "year": int(year),
        "uprating_year": year + 1,
        "reference": reference,
        "reference_description": ref_desc,
        "svar_cpi_yoy_pct": round(svar_cpi, 3),
        "reference_cpi_yoy_pct": round(ref_cpi, 3),
        "cpi_gap_pp": round(gap_pp, 3),
        "svar": {
            "forecast_origin": fc["forecast_origin"],
            "provenance": fc["provenance"],
            "draws": fc["draws"],
            "accepted_draws": fc["accepted_draws"],
            "ess": fc["ess"],
            "warnings": fc["warnings"],
            "cpi_inflation_yoy": [cpi_rows[q] for q in quarters],
        },
        "parameters": parameters,
        "reform": reform,
        "microsim": micro,
        "assumptions": assumptions,
        "caveats": caveats,
        "headline": (
            f"If CPI inflation runs {gap_pp:+.2f}pp against the reference "
            f"in {year}, the April {year + 1} uprating of these benefits "
            f"{'saves' if budget_bn >= 0 else 'costs'} "
            f"£{abs(budget_bn):.1f}bn/year."
        ),
    }
    out["score"] = _incidence_score_block(
        model_id="svar+microsim",
        model_class="svar overlay on microsim",
        analysis_type="inflation uprating incidence (experimental)",
        country="uk",
        year=year + 1,
        reform=reform,
        micro=micro,
        assumptions=assumptions,
        caveats=caveats,
        baseline=(
            f"PolicyEngine baseline policy for {year + 1}, uprating gap "
            f"referenced to {ref_desc}"
        ),
        data_vintage=(
            f"PolicyEngine dataset {micro.get('dataset', dataset or 'default')}; "
            f"UK SVAR conditioned through {fc['forecast_origin']}"
        ),
        horizon=f"annual {year + 1} (April uprating of the {year} CPI gap)",
        basis_suffix=(
            "from CPI-gap-scaled statutory uprating of the curated "
            "benefit parameters"
        ),
    )
    return out


# ---------------------------------------------------------------------------
# Unified reform scoring across the suite
# ---------------------------------------------------------------------------

SCORE_MODELS = ("og", "obr", "microsim", "og+microsim")

# Models that exist in the suite but deliberately have NO PolicyEngine-reform
# bridge, mapped to the error explaining what to use instead. score_reform must
# never silently accept one of these and return a number: there is no mapping
# from a PolicyEngine reform to these models' levers, so anything it returned
# would be a plausible-looking wrong answer.
SCORE_MODELS_WITHOUT_REFORM_BRIDGE = {
    "frbus": (
        "FRB/US has no PolicyEngine-reform bridge, by design: there is no "
        "mapping today from a PolicyEngine US reform to FRB/US fiscal levers, "
        "and inventing one would produce plausible-looking wrong numbers. Raw "
        "variable shocks are the supported entry point — use the frbus_shock "
        "tool (or `pe-macro frbus-shock`) with a lever and shock size in model "
        "units, and frbus_list_variables to discover the levers and their "
        "units. For who bears a FRB/US shock at household resolution "
        "(deciles, winners/losers through the automatic stabilizers), use "
        "frbus_shock_incidence (`pe-macro frbus-shock-incidence`)."
    ),
    "hank": (
        "The US HANK member has no PolicyEngine-reform bridge, by design: it "
        "scores stylized aggregate shocks (monetary, fiscal_spending, "
        "productivity), not detailed tax reforms, and no mapping exists from "
        "a PolicyEngine US reform to its three exogenous instruments — "
        "inventing one would produce plausible-looking wrong numbers. Use the "
        "hank_shock tool (or `pe-macro hank-shock`) with a shock kind, size "
        "and persistence in model units; hank_summary documents the kinds "
        "and their units. For who bears a HANK shock at household "
        "resolution (deciles, winners/losers through the automatic "
        "stabilizers), use hank_shock_incidence "
        "(`pe-macro hank-shock-incidence`)."
    ),
    "define": (
        "DEFINE-UK has no PolicyEngine-reform bridge, by design: it runs a "
        "curated set of upstream climate-policy scenarios, and no mapping "
        "exists from a PolicyEngine statutory reform to those scenario "
        "definitions — inventing one would produce plausible-looking wrong "
        "numbers. Use the define_scenario tool (or `pe-macro define-scenario "
        "<name>`) with a scenario from define_list_scenarios; it returns "
        "deltas against the model's own baseline, never levels. For who "
        "bears a scenario at household resolution, use "
        "define_scenario_incidence (`pe-macro define-incidence`)."
    ),
    "svar": (
        "The Bank of England SVAR has no PolicyEngine-reform bridge, by "
        "design: it is the baseline/conditioning member — it identifies "
        "shocks and forecasts the economy that reforms are scored against, "
        "and no mapping exists from a PolicyEngine reform to its structural "
        "shocks, so inventing one would produce plausible-looking wrong "
        "numbers. Use forecast_uk (`pe-macro forecast`) for the outlook and "
        "latest_shocks (`pe-macro shocks`) for the identified shocks. To "
        "score a reform against that economy, use model='obr'. For who bears "
        "the SVAR's inflation path at household resolution, use "
        "svar_inflation_incidence (`pe-macro svar-inflation-incidence`)."
    ),
}
SCORE_MODELS_WITHOUT_REFORM_BRIDGE["us-hank"] = (
    SCORE_MODELS_WITHOUT_REFORM_BRIDGE["hank"]
)
SCORE_MODELS_WITHOUT_REFORM_BRIDGE["define-uk"] = (
    SCORE_MODELS_WITHOUT_REFORM_BRIDGE["define"]
)
# The site prints "frb-us"; the registry key for the refusal was only "frbus",
# so the id a reader copies off the page fell through to the bare enum error
# while every other display id got the written-for-it explanation.
SCORE_MODELS_WITHOUT_REFORM_BRIDGE["frb-us"] = (
    SCORE_MODELS_WITHOUT_REFORM_BRIDGE["frbus"]
)
SCORE_MODELS_WITHOUT_REFORM_BRIDGE["boe-svar"] = (
    SCORE_MODELS_WITHOUT_REFORM_BRIDGE["svar"]
)


def _validate_reform(reform) -> None:
    """Backwards-compatible alias: validate and discard the normalised form."""
    validate_reform(reform)


def score_reform(
    country: str,
    reform: dict,
    model: str,
    start_year: int = 2026,
    max_iter: int = OG_DEFAULT_MAX_ITER,
    years: int = 5,
    dataset: str | None = None,
) -> dict:
    """Score a PolicyEngine reform with one of the suite's scoring models.

    One reform vocabulary across the suite: ``reform`` is the same flat
    {parameter_path: value} dict the microsimulation tools take
    (pe_population_impact, pe_household_impact). Each model consumes it
    through its declared contract, and every result carries a common
    ``"score"`` block (ScoreResult, issue #10) so results are comparable
    side by side:

    - "og": the reform enters through PolicyEngine-estimated tax functions
      (long-run steady-state general-equilibrium comparison; UK only).
      Extra arg: max_iter.
    - "obr": the microsim static-costing bridge (issue #9): PolicyEngine
      population costing per year in the window enters the OBR emulator as
      an HHDI shock path; second-round demand effects come out. UK only.
      Extra args: years (window length), dataset. Raw exogenous-variable
      shocks in model units remain available via obr_shock.
    - "microsim": PolicyEngine population microsimulation itself (static
      annual costing + distribution, no macro feedback). UK or US.
      Extra arg: dataset.
    - "og+microsim": dynamic scoring (issue #11): OG-UK long-run wage and
      labour-supply changes become an EconomicAssumptions overlay applied
      as direct input scaling of the reform simulation's employment-income
      arrays, scored against the stock baseline. UK only. Extra args:
      max_iter, dataset.

    "frbus", "hank"/"us-hank", "define"/"define-uk" and "svar"/"boe-svar" are
    deliberately NOT accepted and raise an explanation naming the tool to use
    instead (see SCORE_MODELS_WITHOUT_REFORM_BRIDGE). None of them has a
    PolicyEngine-reform bridge, so returning a number would be a
    plausible-looking wrong answer.
    """
    # Checked before country/reform validation so the caller gets the real
    # reason ("frbus has no reform bridge") rather than being sent off to fix
    # an unrelated argument first.
    if isinstance(model, str):
        model = model.strip().lower()  # 'OBR' is not a different model
    if model in SCORE_MODELS_WITHOUT_REFORM_BRIDGE:
        raise ValueError(SCORE_MODELS_WITHOUT_REFORM_BRIDGE[model])
    country = _validate_country(country)
    reform = validate_reform(reform)
    if model not in SCORE_MODELS:
        prefix = "model is required and " if model is None else ""
        raise ValueError(
            f"{prefix}model must be one of {SCORE_MODELS}, got {model!r}. "
            "'microsim' is the fast static population costing; 'obr' adds "
            "macro feedback; 'og' is the long-run OLG comparison."
        )
    if model == "og":
        if country != "uk":
            raise ValueError(
                "the OG member is UK-only (OG-UK); country must be 'uk'"
            )
        return og_score_reform(
            reform=reform, start_year=start_year, max_iter=max_iter
        )
    if model == "obr":
        if country != "uk":
            raise ValueError(
                "the OBR member is UK-only; country must be 'uk'"
            )
        return obr_score_reform(
            reform=reform, start_year=start_year, years=years, dataset=dataset
        )
    if model == "microsim":
        return pe_population_impact(
            country=country, reform=reform, year=start_year, dataset=dataset
        )
    if model == "og+microsim":
        if country != "uk":
            raise ValueError(
                "the og+microsim member is UK-only (OG-UK); country must "
                "be 'uk'"
            )
        return dynamic_population_reform_impact(
            country=country, reform=reform, year=start_year,
            dataset=dataset, max_iter=max_iter,
        )
    raise ValueError(f"model must be one of {SCORE_MODELS}, got {model!r}")


# ---------------------------------------------------------------------------
# Cheap summary from the repo's committed results
# ---------------------------------------------------------------------------

def _parse_kv_lines(text: str) -> list[str]:
    return [ln.strip("- ").strip() for ln in text.splitlines()
            if ln.strip().startswith("- ")]


def _parse_md_table(text: str, heading: str) -> list[dict]:
    """Parse the first markdown pipe table after a heading line containing `heading`."""
    lines = text.splitlines()
    try:
        start = next(i for i, ln in enumerate(lines)
                     if ln.startswith("#") and heading in ln)
    except StopIteration:
        return []
    rows, header = [], None
    for ln in lines[start + 1:]:
        if ln.strip().startswith("|"):
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if all(re.fullmatch(r":?-+:?", c) for c in cells):
                continue
            if header is None:
                header = cells
            else:
                rows.append(dict(zip(header, cells)))
        elif header is not None:
            break
    return rows


def svar_summary() -> dict:
    """Parse the SVAR repo's committed results (no estimation; instant).

    Reads summary.md and forecast_summary.md via boe_var.data.results_dir(),
    which resolves the repo checkout when present and the packaged snapshot
    otherwise (so this works from a bare pip install).
    """
    try:
        from boe_var.data import results_dir
        rdir = results_dir()
    except ImportError:
        env = os.environ.get(BOE_VAR_REPO_ENV)
        if not env:
            return {
                "error": (
                    "boe_var is not installed and POLICYENGINE_MACRO_BOE_VAR_REPO is "
                    "not set; install the SVAR package (pip install git+"
                    "https://github.com/PolicyEngine/boe-var-model) or point "
                    "POLICYENGINE_MACRO_BOE_VAR_REPO at a boe-var-model checkout"
                )
            }
        rdir = Path(env) / "results"
    summary_path = rdir / "summary.md"
    fsummary_path = rdir / "forecast_summary.md"
    out: dict = {
        "source": _portable_path(rdir),
        "provenance": _provenance(
            model_id="boe-svar",
            distribution="boe_var",
            data_vintage="estimation through 2025Q3; conditioning data through 2026Q3",
            baseline="committed replication and forecast artefacts",
        ),
    }

    if summary_path.exists():
        text = summary_path.read_text()
        # Two FEVD tables, and which one a caller compares to the paper
        # matters. ``fevd_1yr_headline`` is the sum of per-shock posterior
        # medians renormalised to 100% — the historical presentation, kept
        # for continuity. ``fevd_1yr_group_shares`` forms the group share on
        # every accepted draw and reports its posterior mean, which is what
        # the paper's Figure 4 plots ("the mean of the sum") and what its
        # ~40% / ~50% refer to. Renormalising inflates the identified shares
        # by about a third here, because the per-shock medians sum to ~0.62
        # (GDP) and ~0.71 (CPI) rather than to 1.
        #
        # The heading match is a substring of the heading rather than the
        # whole of it: the upstream heading gained "(4-quarter-ahead forecast
        # error)" when the off-by-one was fixed, and an exact-ish match
        # returned an empty table with no error anywhere.
        out["replication"] = {
            "metadata": _parse_kv_lines(text.split("##")[0]),
            "fevd_1yr_headline": _parse_md_table(text, "FEVD at"),
            "fevd_1yr_group_shares": _parse_md_table(
                text, "Posterior of the group share"),
            "fevd_note": (
                "fevd_1yr_headline renormalises a sum of per-shock medians to "
                "100%; compare fevd_1yr_group_shares (mean column) to the "
                "paper, which reports shares of total variance and leaves "
                "roughly 20% with the unidentified shocks."
            ),
        }
    else:
        out["replication"] = {"error": f"missing {summary_path}"}

    if fsummary_path.exists():
        text = fsummary_path.read_text()
        out["forecast_revision"] = {
            "metadata": _parse_kv_lines(text.split("##")[0]),
            "latest_shock_signs": _parse_md_table(text, "P(sign)"),
            "composite_irf": _parse_kv_lines(
                text.split("Composite impulse response")[-1].split("##")[0]
            ),
        }
    else:
        out["forecast_revision"] = {"error": f"missing {fsummary_path}"}
    return out


# ---------------------------------------------------------------------------
# DEFINE-UK (local-only): curated climate-policy scenario deltas.
# The upstream R code is unlicensed and never hosted; the adapter package
# `define_uk` reads a locally cached run at a pinned commit. On the hosted
# server (or any environment without the package/cache) these functions
# return run instructions instead of raising — the same local-only contract
# as the OG model.

_DEFINE_INSTRUCTIONS = {
    "model": "define-uk",
    "available": False,
    "how_to_run": (
        "DEFINE-UK is local-only (unlicensed upstream; never hosted). "
        "Install the adapter: pip install "
        "git+https://github.com/PolicyEngine/define-uk-model — then produce "
        "the cached run once with `python -c \"import define_uk.runner as r; "
        "r.run()\"` (needs R >= 4.0 with the upstream packages) and rerun "
        "this command. Results are scenario DELTAS vs baseline, experimental."
    ),
}


def define_list_scenarios() -> dict:
    """Curated DEFINE-UK scenario registry, or run instructions if the
    local adapter/cache is unavailable."""
    try:
        from define_uk import scenarios as _sc
        return {"model": "define-uk", "available": True,
                "scenarios": _sc.list_scenarios()}
    except ImportError:
        return dict(_DEFINE_INSTRUCTIONS)


# Extra series the microsim incidence overlay needs on top of the default
# reporting variables: nominal household disposable income, the price
# level, and the real wage.
DEFINE_INCIDENCE_VARIABLES = ("YD_HH", "P", "WR")


def define_scenario(
    name: str, horizon_years: int = 15, incidence: bool = False
) -> dict:
    """Annualised scenario deltas vs baseline from the cached pinned
    upstream run, with mandatory deltas-only framing; or run instructions
    if the local adapter/cache is unavailable.

    ``incidence=True`` adds DEFINE_INCIDENCE_VARIABLES to the returned
    series, producing a payload define_scenario_incidence accepts."""
    try:
        from define_uk import scenarios as _sc
    except ImportError:
        return dict(_DEFINE_INSTRUCTIONS)
    horizon_years = _bounded_int("horizon_years", horizon_years, 1, 15)
    variables = _sc.DEFAULT_VARIABLES + DEFINE_INCIDENCE_VARIABLES \
        if incidence else _sc.DEFAULT_VARIABLES
    # define-uk-model#15: a cached solve that breaks stock-flow consistency is
    # refused with StockFlowInconsistent, a ValueError subclass. The name IS
    # in the listing, so it must not fall into the "unknown scenario" branch
    # below (issue #203 item 1). Older adapters lack the class.
    refused = getattr(_sc, "StockFlowInconsistent", None)
    try:
        result = _sc.run_scenario(
            name, variables=variables, horizon_years=horizon_years,
        )
    except FileNotFoundError as e:
        out = dict(_DEFINE_INSTRUCTIONS)
        out["error"] = str(e)
        return out
    except Exception as e:
        if refused is not None and isinstance(e, refused):
            return {
                "model": "define-uk",
                "available": False,
                "refused": "stock-flow inconsistent",
                "scenario": name,
                "error": str(e),
                "how_to_run": (
                    f"{name!r} is a listed scenario, but its cached DEFINE-UK "
                    "solve breaks stock-flow consistency (sectoral net "
                    "lending does not sum to zero), so its deltas are not "
                    "served as results. Re-solve the scenario upstream, or "
                    "pick another scenario from define_list_scenarios."
                ),
            }
        # define-uk-model#36: BaselineParameterMismatch, also a ValueError.
        # Matched by class name over the MRO, so it needs no adapter that
        # has the class and still catches a subclass.
        if any(
            c.__name__ == "BaselineParameterMismatch" for c in type(e).__mro__
        ):
            return {
                "model": "define-uk",
                "available": False,
                "refused": "baseline parameter mismatch",
                "scenario": name,
                "error": str(e),
                "how_to_run": (
                    f"{name!r} is a listed scenario, but its cached DEFINE-UK "
                    "parameters differ from the Baseline's outside the policy "
                    "levers, so its deltas would carry that difference as "
                    "well as the policy and are not served as results. The "
                    "cached run has to be redone upstream with a matched "
                    "Baseline; meanwhile pick another scenario from "
                    "define_list_scenarios."
                ),
            }
        if isinstance(e, KeyError):
            # Unknown scenario name: the adapter IS installed, so install
            # instructions would mislead — point at the listing tool.
            return {
                "model": "define-uk",
                "available": False,
                "error": f"Unknown DEFINE-UK scenario {name!r}: {e}",
                "how_to_run": (
                    "Run `pe-macro define-scenarios` (or the "
                    "define_list_scenarios tool) to list the valid scenario "
                    "names, then retry with one of them."
                ),
            }
        if isinstance(e, ValueError):
            # A known scenario the adapter could not serve for another
            # reason (e.g. a cached run with no departure from baseline).
            return {
                "model": "define-uk",
                "available": False,
                "scenario": name,
                "error": f"DEFINE-UK adapter refused {name!r}: {e}",
                "how_to_run": (
                    "The scenario name is valid; the cached run could not be "
                    "served. Check the cached DEFINE-UK run (define_uk."
                    "runner.run()) and retry."
                ),
            }
        raise
    result["model"] = "define-uk"
    result["available"] = True
    # Every other member records provenance; DEFINE-UK returned none, so a
    # served scenario carried no package version or source URL at all.
    result.setdefault("provenance", _provenance(
        model_id="define-uk",
        distribution="define-uk-model",
        data_vintage="cached upstream DEFINE-UK scenario solves",
        baseline="DEFINE-UK model baseline",
    ))
    return result


def define_scenario_incidence(
    scenario: str,
    year: int = 2030,
    income_concept: str = "disposable_income",
    dataset: str | None = None,
    define_payload: dict | None = None,
) -> dict:
    """Household-level incidence of a DEFINE-UK climate-policy scenario
    (experimental): who bears the scenario, household by household.

    ``define_payload`` accepts a pre-computed define_scenario result (run
    with ``incidence=True`` / `pe-macro define-scenario <name> --incidence
    --json`) so the DEFINE deltas and the microsim can run in separate
    environments — the SAME local-only contract as everything DEFINE: the
    unlicensed upstream never runs hosted, but its numeric deltas may
    travel. On a host without the adapter and without a payload, this
    returns run instructions instead of results. The payload's scenario
    must match the argument; mixing is refused.

    Pipeline (mirrors frbus_shock_incidence / hank_shock_incidence):
      1. define_scenario with the incidence variables (YD_HH, P, WR —
         annual % deltas vs baseline);
      2. EconomicAssumptions.from_define_scenario — the ``year`` delta
         becomes a pre-tax earnings factor ('disposable_income' =
         YD_HH% − P%, 'real_wage' = WR%);
      3. the factor scales the UK population microsimulation's
         employment-income inputs (reform-free: policy is identical on
         both sides), so deciles/winners/losers and the budget change are
         the scenario's incidence THROUGH THE AUTOMATIC STABILIZERS.

    NOT reform scoring: score_reform keeps refusing model='define' (no
    statute mapping). UK only. Deltas only, never levels.
    """
    from policyengine_macro.assumptions import (
        SCALED_INPUT_VARIABLES, EconomicAssumptions,
    )

    if define_payload is not None:
        got = define_payload.get("scenario")
        if got != scenario:
            raise ValueError(
                f"define_payload was produced for scenario {got!r}, not "
                f"{scenario!r}; refusing to mix them — pass the unmodified "
                "output of `pe-macro define-scenario "
                f"{scenario} --incidence --json`"
            )
        payload = define_payload
    else:
        payload = define_scenario(scenario, incidence=True)
        if not payload.get("available") and (
            "refused" in payload
            or str(payload.get("error", "")).startswith(
                ("Unknown DEFINE-UK", "DEFINE-UK adapter refused")
            )
        ):
            # The adapter is installed and answered: a remote-payload
            # workaround would not help, so pass its reason through as is.
            return dict(payload)
        if not payload.get("available"):
            out = dict(payload)
            out["how_to_run"] = (
                "DEFINE-UK incidence needs the scenario deltas. Either run "
                "locally with the adapter installed, or produce the deltas "
                "on a machine that has it — `pe-macro define-scenario "
                f"{scenario} --incidence --json > deltas.json` — and pass "
                "them via define_payload (MCP) / --define-payload (CLI): "
                "only numbers travel, never the unlicensed upstream code. "
                + out.get("how_to_run", "")
            )
            return out

    ea = EconomicAssumptions.from_define_scenario(
        payload, year=year, income_concept=income_concept,
    )
    modifier = ea.input_scaling_modifier()
    micro = _pe_population_incidence(
        country="uk", year=year, dataset=dataset, modifier=modifier,
        label=f"DEFINE-UK {scenario} earnings incidence ({year})",
    )

    assumptions = ea.assumption_strings()
    caveats = ea.caveat_strings() + list(payload.get("caveats", []))
    out = {
        "model": "DEFINE-UK scenario + PolicyEngine population "
                 "microsimulation",
        "available": True,
        "country": "uk",
        "scenario": scenario,
        "year": int(year),
        "income_concept": income_concept,
        "define": payload,
        "economic_assumptions": ea.model_dump(),
        "application": {
            "method": "input-scaling",
            "variables_tried": list(SCALED_INPUT_VARIABLES),
            "earnings_factor": ea.earnings_factor,
            "applied": modifier is not None,
        },
        "microsim": micro,
        "assumptions": assumptions,
        "caveats": caveats,
    }
    out["score"] = _incidence_score_block(
        model_id="define+microsim",
        model_class="ecological SFC overlay on microsim",
        analysis_type="scenario incidence (experimental)",
        country="uk",
        year=year,
        reform={},
        micro=micro,
        assumptions=assumptions,
        caveats=caveats,
        baseline=(
            f"PolicyEngine baseline policy for {year}, with the DEFINE-UK "
            f"{scenario} scenario's {year} deltas applied as a pre-tax "
            "earnings overlay"
        ),
        data_vintage=(
            f"PolicyEngine dataset {micro.get('dataset', dataset or 'default')}; "
            "DEFINE-UK 1.1 upstream at pinned commit 846081a"
        ),
        horizon=f"annual {year}, one calendar year of the delta path",
        basis_suffix=(
            "from the climate-policy scenario through the automatic "
            "stabilizers (no reform)"
        ),
    )
    return out
