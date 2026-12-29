"""Wiring / integration tests.

Verify that everything is bolted together: every MCP tool is registered with a
description and schema and dispatches to core; every CLI subcommand runs and
emits valid JSON with --json; and the adapters reject bad input with clear
errors instead of crashing.

Kept fast: the introspection and pure-Python paths need no heavy model import,
and the couple of checks that touch a model (SVAR summary via boe_var) skip
cleanly when it is unavailable. Full solves live behind the `slow` marker, so
this whole module runs in the default (non-slow) suite in seconds.
"""

from __future__ import annotations

import asyncio
import json

import pytest
from click.testing import CliRunner

from policyengine_macro import core, mcp_server
from policyengine_macro.cli import main

# The full tool surface the server must expose (README + mcp_server.py).
EXPECTED_TOOLS = {
    "score_reform",
    "list_reform_variables",
    "forecast_uk",
    "latest_shocks",
    "model_summary",
    "calculate_household",
    "household_reform_impact",
    "list_reform_parameters",
    "population_reform_impact",
    "obr_shock",
}


# ---------------------------------------------------------------------------
# MCP tool registration + schemas
# ---------------------------------------------------------------------------

def _registered_tools() -> dict:
    return {t.name: t for t in asyncio.run(mcp_server.mcp.list_tools())}


def test_all_mcp_tools_registered():
    assert EXPECTED_TOOLS <= set(_registered_tools())


def test_mcp_tools_have_descriptions_and_object_schemas():
    for name, tool in _registered_tools().items():
        assert tool.description and tool.description.strip(), f"{name}: no description"
        schema = tool.inputSchema
        assert isinstance(schema, dict), f"{name}: no input schema"
        assert schema.get("type") == "object", f"{name}: schema not an object"


@pytest.mark.parametrize(
    "tool, params",
    [
        ("score_reform", {"country", "reform", "model"}),
        ("obr_shock", {"var", "shock", "periods"}),
        ("forecast_uk", {"horizons", "draws"}),
        ("latest_shocks", {"draws"}),
        ("calculate_household", {"country", "people"}),
        ("household_reform_impact", {"country", "people", "reform"}),
        ("population_reform_impact", {"country", "reform"}),
    ],
)
def test_mcp_tool_schema_exposes_expected_params(tool, params):
    props = set(_registered_tools()[tool].inputSchema.get("properties", {}))
    assert params <= props, f"{tool} missing {params - props}"


def test_expensive_mcp_inputs_publish_safe_schema_bounds():
    tools = _registered_tools()
    obr_periods = tools["obr_shock"].inputSchema["properties"]["periods"]
    forecast = tools["forecast_uk"].inputSchema["properties"]
    shocks_draws = tools["latest_shocks"].inputSchema["properties"]["draws"]

    # 25 = 2025Q1..2031Q1, the OBR databank window (core._OBR_MAX_PERIODS).
    # Optional since 26 Dec 2026 (Bank Rate has its own default length), so the
    # bounds sit on the integer branch of the schema.
    (obr_periods,) = (s for s in obr_periods["anyOf"] if s["type"] == "integer")
    assert (obr_periods["minimum"], obr_periods["maximum"]) == (1, core._OBR_MAX_PERIODS) == (1, 25)
    assert (forecast["horizons"]["minimum"], forecast["horizons"]["maximum"]) == (
        1,
        40,
    )
    assert (forecast["draws"]["minimum"], forecast["draws"]["maximum"]) == (
        50,
        10_000,
    )
    assert (shocks_draws["minimum"], shocks_draws["maximum"]) == (50, 10_000)


# ---------------------------------------------------------------------------
# MCP thin wrappers dispatch to core (instant tools, no heavy solve)
# ---------------------------------------------------------------------------

def test_mcp_list_reform_variables_wired():
    out = mcp_server.list_reform_variables()
    assert isinstance(out, list) and out
    assert {"CGG", "TCPRO"} <= {v["var"] for v in out}
    json.dumps(out)


def _no_pe():
    raise ImportError("fast suite: static catalogue only")


def test_mcp_list_reform_parameters_wired(monkeypatch):
    monkeypatch.setattr(core, "_import_pe", _no_pe)
    out = mcp_server.list_reform_parameters()
    assert isinstance(out, list) and len(out) >= 8
    assert all({"country", "path", "description", "unit"} <= set(p) for p in out)
    json.dumps(out)


def test_mcp_model_summary_wired():
    pytest.importorskip("boe_var")
    out = mcp_server.model_summary()
    assert {"replication", "forecast_revision"} <= set(out)
    json.dumps(out)


# ---------------------------------------------------------------------------
# CLI subcommands run and emit valid JSON with --json
# ---------------------------------------------------------------------------

@pytest.fixture
def runner():
    return CliRunner()


def _json_ok(result):
    assert result.exit_code == 0, result.output
    return json.loads(result.output)


def test_cli_help_lists_all_commands(runner):
    out = runner.invoke(main, ["--help"]).output
    for cmd in [
        "score", "compare", "obr-shock", "variables", "forecast", "shocks", "summary",
        "parameters", "household", "household-impact", "population-impact",
        "og-score", "og-baseline",
    ]:
        assert cmd in out, f"CLI help missing subcommand {cmd!r}"


def test_cli_variables_json(runner):
    data = _json_ok(runner.invoke(main, ["variables", "--json"]))
    assert isinstance(data, list)
    assert {"CGG", "TCPRO"} <= {v["var"] for v in data}
    for v in data:
        assert {"var", "description", "units", "investment_closure"} <= set(v)


def test_cli_parameters_json(runner, monkeypatch):
    monkeypatch.setattr(core, "_import_pe", _no_pe)
    data = _json_ok(runner.invoke(main, ["parameters", "--json"]))
    assert isinstance(data, list) and len(data) >= 8
    assert all({"country", "path", "description", "unit"} <= set(p) for p in data)


def test_cli_summary_json(runner):
    pytest.importorskip("boe_var")
    data = _json_ok(runner.invoke(main, ["summary", "--json"]))
    assert "replication" in data and "forecast_revision" in data


# ---------------------------------------------------------------------------
# Bad input is reported with a clear error, not a crash
# ---------------------------------------------------------------------------

def test_cli_malformed_json_people(runner):
    res = runner.invoke(main, ["household", "--country", "uk", "--people", "not-json"])
    assert res.exit_code != 0
    assert "valid JSON" in res.output


def test_cli_household_requires_people(runner):
    res = runner.invoke(main, ["household", "--country", "uk"])
    assert res.exit_code != 0
    assert "people" in res.output.lower()


def test_cli_score_requires_reform_and_model(runner):
    res = runner.invoke(main, ["score", "--model", "og"])
    assert res.exit_code != 0
    assert "reform" in res.output.lower()
    res = runner.invoke(main, ["score", "--reform", '{"x": 1}'])
    assert res.exit_code != 0
    assert "model" in res.output.lower()


def test_cli_score_obr_corp_tax_is_clear_error(runner):
    """A corporation-tax reform must be refused with a pointer to the direct
    TCPRO lever, before any heavy model import."""
    res = runner.invoke(main, [
        "score", "--reform", '{"gov.hmrc.corporation_tax.main_rate": 0.2}',
        "--model", "obr",
    ])
    assert res.exit_code != 0
    assert "Traceback" not in res.output
    assert "TCPRO" in res.output


def test_cli_compare_bad_model_is_clean_error(runner):
    # "svar" is no longer a bad model name — it is a known member that refuses
    # reform scoring with an explanation — so an unknown name is needed to
    # exercise the enum fallback.
    res = runner.invoke(main, [
        "compare", "--reform", '{"x": 1}', "--models", "not-a-model",
    ])
    assert res.exit_code != 0
    assert "Traceback" not in res.output
    assert "model must be one of" in res.output


def test_cli_compare_names_the_alternative_for_a_model_that_cannot_score(runner):
    """A member that deliberately has no reform bridge says so, and says what
    to use instead — the whole point of the explicit refusal."""
    res = runner.invoke(main, [
        "compare", "--reform", '{"x": 1}', "--models", "svar",
    ])
    assert res.exit_code != 0
    assert "Traceback" not in res.output
    assert "no PolicyEngine-reform bridge" in res.output
    assert "forecast_uk" in res.output


def test_cli_obr_shock_requires_var(runner):
    res = runner.invoke(main, ["obr-shock", "--shock", "1000"])
    assert res.exit_code != 0
    assert "var" in res.output.lower()


def test_cli_rejects_invalid_country_choice(runner):
    # click.Choice(["uk","us"]) rejects before any model import.
    res = runner.invoke(main, ["household", "--country", "fr", "--people", "[]"])
    assert res.exit_code != 0
    assert "fr" in res.output


# ---------------------------------------------------------------------------
# core adapters reject bad input with a clear error (no heavy import needed:
# these validate before importing the underlying model)
# ---------------------------------------------------------------------------

def test_core_household_bad_country_raises():
    with pytest.raises(ValueError):
        core.pe_household("fr", [{"age": 30}])


def test_core_household_impact_requires_reform():
    with pytest.raises(ValueError):
        core.pe_household_impact("uk", [{"age": 30}], reform={})


def test_core_population_impact_validation():
    with pytest.raises(ValueError):
        core.pe_population_impact("uk", reform={})
    with pytest.raises(ValueError):
        core.pe_population_impact("fr", reform={"x": 1})


# ---------------------------------------------------------------------------
# End-to-end CLI wiring through the real models (slow: OBR solve / PE import)
# ---------------------------------------------------------------------------

@pytest.mark.slow
def test_cli_obr_shock_json_end_to_end(runner):
    data = _json_ok(runner.invoke(
        main, ["obr-shock", "--var", "CGG", "--shock", "1250", "--periods", "4", "--json"]
    ))
    assert data["var"] == "CGG"
    assert len(data["results"]) >= 4
    assert data["results"][0]["delta_gdp_bn"] > 0


@pytest.mark.slow
def test_cli_forecast_json_end_to_end(runner):
    data = _json_ok(runner.invoke(
        main, ["forecast", "--horizons", "4", "--draws", "100", "--json"]
    ))
    assert data["horizons"] == 4
    assert len(data["gdp_growth_yoy"]) == 4


@pytest.mark.slow
def test_cli_household_json_end_to_end(runner):
    data = _json_ok(runner.invoke(main, [
        "household", "--country", "uk",
        "--people", '[{"age":35,"employment_income":50000}]', "--json",
    ]))
    assert data["currency"] == "GBP"
    assert data["summary"]["income_tax_by_person"][0] > 0


@pytest.mark.slow
def test_core_obr_extreme_shock_is_wellformed():
    # An out-of-range shock should still solve to well-formed output, not crash.
    res = core.obr_shock(var="CGG", shock=1_000_000, periods=2)
    assert res["periods"] == 2 and len(res["results"]) >= 2
    json.dumps(res)


def test_cli_obr_shock_closure_tristate(runner, monkeypatch):
    """Omitted --investment-closure must reach core as None (per-variable
    default), not False — the TCPRO zero-effects footgun (review #15.1)."""
    seen = []

    def fake_obr_shock(**kwargs):
        seen.append(kwargs["investment_closure"])
        return {"name": "x", "var": "TCPRO", "shock": -0.05, "periods": 1,
                "investment_closure": True, "results": [],
                "cumulative_delta_gdp_bn_over_shock_periods": 0.0,
                "peak_pct_gdp": 0.0, "peak_period": "2025Q1"}

    monkeypatch.setattr(core, "obr_shock", fake_obr_shock)
    for args, expected in [
        (["obr-shock", "--var", "TCPRO", "--shock", "-0.05", "--json"], None),
        (["obr-shock", "--var", "TCPRO", "--shock", "-0.05",
          "--investment-closure", "--json"], True),
        (["obr-shock", "--var", "TCPRO", "--shock", "-0.05",
          "--no-investment-closure", "--json"], False),
    ]:
        res = runner.invoke(main, args)
        assert res.exit_code == 0, res.output
        assert seen[-1] is expected


def test_cli_wrong_shaped_reform_is_clean_error(runner):
    """Valid JSON of the wrong shape ('[]', '{}') must be a Click error,
    never a traceback (review #15.4)."""
    for cmd in (["score", "--model", "og"], ["og-score"]):
        for bad in ("[]", "{}"):
            res = runner.invoke(main, cmd + ["--reform", bad])
            assert res.exit_code != 0
            assert "Traceback" not in res.output
            assert "non-empty" in res.output


def test_cli_score_names_the_alternative_for_a_model_without_a_reform_bridge(runner):
    """`--model svar` must reach core's explanation, not click's usage error.

    --model was a click.Choice over SCORE_MODELS, so click rejected every
    known-but-unbridgeable member with a bare "invalid choice" listing the
    valid names — the exact unhelpful message core.score_reform was given
    explicit refusals to replace. The refusals existed and no CLI user could
    ever see them.
    """
    for model, expected in (("svar", "forecast_uk"), ("hank", "hank_shock")):
        res = runner.invoke(main, [
            "score", "--country", "uk", "--reform", '{"x": 1}', "--model", model,
        ])
        assert res.exit_code != 0
        assert "Traceback" not in res.output
        assert "no PolicyEngine-reform bridge" in res.output, (model, res.output)
        assert expected in res.output, (model, res.output)


def test_cli_score_still_rejects_a_genuinely_unknown_model(runner):
    """Opening up the option must not swallow typos."""
    res = runner.invoke(main, [
        "score", "--country", "uk", "--reform", '{"x": 1}', "--model", "not-a-model",
    ])
    assert res.exit_code != 0
    assert "Traceback" not in res.output
    assert "model must be one of" in res.output


def test_obr_shock_carries_the_lever_caveat_in_the_payload():
    """None of the three OBR levers reads straight, and the payload says so.

    Measured in the model repo: under the default closure CGIPS moves total
    fixed investment by exactly zero in all twelve quarters (business
    investment moves only as an accounting offset), and
    TCPRO's response converges only slowly (a 12-quarter run captures ~40%
    of the plateau, since the 2026-08 log-space anchor fix gave it a steady
    state at all). A docstring does not reach an MCP caller reading a JSON
    result, so the caveat travels with the numbers.

    CGG carries one too, as of 2026-08. It was previously exempt because the
    "~1 by construction" reading was documented on the website -- but the
    website is exactly what an MCP caller never sees, which is the reason
    the other two levers carry caveats at all. Measured at obr 0e44ec8
    and unchanged at 7159725 (October 2026 EFO), with imports held: +1250/qtr
    gives GDP +1.266bn rising to +1.300bn, a multiplier of 1.01 rising to 1.04
    (0.91 to 0.92 from 4b2c1bb, where imports respond), against the OBR's published 0.45 (1.0000 and flat under
    the old published closure). That is the largest published-vs-modelled gap of any
    lever here, so it is the last one that should have shipped silent.
    """
    from policyengine_macro import core

    levers = {v["var"]: v for v in core.obr_list_variables()}
    assert levers["TCPRO"]["caveat"], "the slow-converging lever declares no caveat"
    assert levers["CGIPS"]["caveat"], "the non-transmitting lever declares no caveat"
    assert "default closure" in levers["CGIPS"]["caveat"]
    assert "investment_closure=True" in levers["CGIPS"]["caveat"]
    assert "price_passthrough=True" in levers["VREC"]["caveat"]
    assert "off by default" in levers["VREC"]["caveat"]
    assert levers["CGG"]["caveat"], "the identity lever declares no caveat"
    assert "0.91" in levers["CGG"]["caveat"], "CGG caveat omits the measured multiplier"
    assert "0.45" in levers["CGG"]["caveat"], "CGG caveat omits the OBR published figure"


def test_obr_bank_rate_and_household_levers_are_listed_with_caveats():
    """R and HHDI_ADDFACTOR are the two levers the site's worked examples and
    drift canaries use, yet the variable list named only CGG, TCPRO and CGIPS,
    so an MCP caller could neither discover them nor read their caveats
    (polish run, 16 Nov 2026)."""
    from policyengine_macro import core

    levers = {v["var"]: v for v in core.obr_list_variables()}
    assert "quote the small_model block" in levers["R"]["caveat"]
    assert "about three times the Bank's" in levers["R"]["caveat"]
    assert "pp" in levers["R"]["units"]
    assert "current_price" in levers["HHDI_ADDFACTOR"]["caveat"]
    assert "positive = household income falls" in levers["HHDI_ADDFACTOR"]["units"]


def test_obr_shock_carries_the_household_ratio_on_both_bases(monkeypatch):
    """The household rows are real GDP but the shock is current-price
    revenue; the payload must carry the model's current-price ratio, the
    one comparable with the OBR's 0.3, not leave callers to form the real one."""
    import pandas as pd
    from policyengine_macro import core

    def fake_run_reform(**kw):
        df = pd.DataFrame({
            "period": ["2025Q1", "2025Q2"], "delta_gdp_bn": [-0.15, -0.21],
            "pct_gdp": [-0.02, -0.03], "delta_cons_m": [-150.0, -210.0],
            "delta_if_m": [0.0, 0.0],
        })
        df.attrs.update(
            gdp_per_revenue_current_price=[0.0987, 0.1405],
            gdp_per_revenue_real=[0.0929, 0.1310],
            gdp_per_revenue_basis_note="compare the current-price ratio",
            solver_converged=True, solver_nonconverged_periods=[],
        )
        return df

    monkeypatch.setattr(core, "_import_obr", lambda: fake_run_reform)
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    out = core.obr_shock("HHDI_ADDFACTOR", 1637.5, periods=2)
    assert out["gdp_per_revenue_current_price"] == [0.0987, 0.1405]
    assert out["gdp_per_revenue_real"] == [0.0929, 0.131]
    assert "current-price" in out["gdp_per_revenue_basis_note"]
    assert "current_price" in out["caveat"]


def test_obr_shock_household_ratio_is_none_after_the_shock_ends(monkeypatch):
    """A household shock shorter than the solve window must not crash.

    The model solves to 2027Q4 at least (12 quarters) and leaves the
    GDP-per-pound ratio None in every quarter after the shock ends. Before
    25 Nov 2026 obr_shock did float(None) on those, so every HHDI_ADDFACTOR
    call with periods < 12 raised TypeError after both solves had run; the
    earlier test missed it by patching the window down to the shocked
    quarters. The window is the real one here.
    """
    import pandas as pd
    from policyengine_macro import core

    quarters = [str(p) for p in pd.period_range("2025Q1", "2027Q4", freq="Q")]
    shocked = 8

    def fake_run_reform(**kw):
        assert kw["end"] == "2027Q4" and kw["periods"] == shocked
        df = pd.DataFrame({
            "period": quarters,
            "delta_gdp_bn": [-0.1] * 12, "pct_gdp": [-0.01] * 12,
            "delta_cons_m": [-100.0] * 12, "delta_if_m": [0.0] * 12,
        })
        tail = [None] * (12 - shocked)
        df.attrs.update(
            gdp_per_revenue_current_price=[0.1] * shocked + tail,
            # NaN is the other way a model marks "undefined"; JSON has none.
            gdp_per_revenue_real=[0.09] * shocked + [float("nan")] * len(tail),
            solver_converged=True, solver_nonconverged_periods=[],
        )
        return df

    monkeypatch.setattr(core, "_import_obr", lambda: fake_run_reform)
    out = core.obr_shock("HHDI_ADDFACTOR", 1000, periods=shocked)
    for key in ("gdp_per_revenue_current_price", "gdp_per_revenue_real"):
        assert len(out[key]) == len(out["results"]) == 12
        assert all(v is not None for v in out[key][:shocked])
        assert out[key][shocked:] == [None] * 4
    # Strict JSON: what the MCP transport has to serialise.
    import json
    json.dumps(out, allow_nan=False)


@pytest.mark.slow
def test_obr_shock_household_lever_real_solve_shorter_than_window():
    """The same path against the installed model, not a mocked frame."""
    pytest.importorskip("obr_macro")
    import json
    from policyengine_macro import core

    out = core.obr_shock("HHDI_ADDFACTOR", 1000, periods=4)
    ratio = out["gdp_per_revenue_current_price"]
    assert len(ratio) == len(out["results"])
    assert all(isinstance(v, float) for v in ratio[:4])
    assert all(v is None for v in ratio[4:])
    json.dumps(out, allow_nan=False)


def _obr_frame(attrs=None):
    import pandas as pd

    df = pd.DataFrame({
        "period": ["2025Q1", "2025Q2"], "delta_gdp_bn": [3.075, 3.01],
        "pct_gdp": [0.437, 0.43], "delta_cons_m": [0.0, -1.0],
        "delta_if_m": [3075.4, 3010.0],
    })
    df.attrs.update(solver_converged=True, solver_nonconverged_periods=[])
    df.attrs.update(attrs or {})
    return df


def test_obr_shock_default_call_forwards_no_overlay(monkeypatch):
    """The opt-in routes are opt-in: a default run makes exactly the call it
    made before price_passthrough existed, and the adapter adds no overlay
    label of its own (the model's attrs, absent from this stub, are the only
    source of mechanical_passthrough)."""
    from policyengine_macro import core

    seen = []

    def fake_run_reform(name, var, shock, start, end, periods, investment_closure):
        seen.append(investment_closure)
        return _obr_frame()

    monkeypatch.setattr(core, "_import_obr", lambda: fake_run_reform)
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    for var in ("CGG", "CGIPS", "VREC"):
        out = core.obr_shock(var, 1000.0, periods=2)
        assert "price_passthrough" not in out
        assert "mechanical_passthrough" not in out
    assert seen == [False, False, False], "an opt-in route was on by default"
    assert "does not transmit" in core.obr_shock("CGIPS", 3000.0, periods=2)["caveat"]


def test_obr_shock_cgips_investment_closure_is_labelled_passthrough(monkeypatch):
    """obr #70: under the opt-in investment closure government investment
    reaches GDP as an identity. The payload must not carry the default
    "does not transmit" caveat, and must carry the model's own label."""
    from policyengine_macro import core

    seen = []

    def fake_run_reform(**kw):
        seen.append(kw)
        return _obr_frame({
            "mechanical_passthrough": True,
            "transmission_note": "Investment closure: identity passthrough.",
            "investment_closure_plateau_fraction": None,
        })

    monkeypatch.setattr(core, "_import_obr", lambda: fake_run_reform)
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    out = core.obr_shock("CGIPS", 3000.0, periods=2, investment_closure=True)
    assert seen[0]["investment_closure"] is True
    assert "price_passthrough" not in seen[0]
    assert out["investment_closure"] is True
    assert out["mechanical_passthrough"] is True
    assert "identity passthrough" in out["transmission_note"]
    assert "identity passthrough" in out["caveat"]
    assert "not a validated" in out["caveat"]
    assert "does not transmit" not in out["caveat"]
    assert out["investment_closure_plateau_fraction"] is None


def test_obr_shock_forwards_the_imports_note(monkeypatch):
    """obr #97: imports do not respond by default, so the GDP effect has no
    import leakage. The model says so in ``attrs["imports_note"]``; an MCP
    caller sees only this payload, so the note must be in it."""
    from policyengine_macro import core

    note = "Imports do not respond in this run."
    attrs = {"imports_note": note}
    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: _obr_frame(dict(attrs)))
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    assert core.obr_shock("CGG", 1250.0, periods=2)["imports_note"] == note
    attrs.clear()
    assert "imports_note" not in core.obr_shock("CGG", 1250.0, periods=2)


def test_obr_shock_says_when_imports_respond_and_why_not(monkeypatch):
    """Imports respond by default since 26 December 2026, on an assumption the
    caller must see; a run that holds them must say why."""
    from policyengine_macro import core

    attrs = {"import_response": True, "import_response_note": "elasticity of 1"}
    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: _obr_frame(dict(attrs)))
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    out = core.obr_shock("CGG", 1250.0, periods=2)
    assert out["import_response"] is True
    assert out["import_response_note"] == "elasticity of 1"
    attrs.clear()
    attrs.update(import_response=False, import_response_off_reason="with X")
    out = core.obr_shock("CGG", 1250.0, periods=2)
    assert out["import_response"] is False
    assert out["import_response_off_reason"] == "with X"
    assert "small_model" not in out


def test_obr_bank_rate_defaults_to_a_year_and_carries_the_small_model(monkeypatch):
    """A Bank Rate question must reach the small model without the caller
    knowing that it covers four quarters at most."""
    from policyengine_macro import core

    seen = []

    def fake(**kw):
        seen.append(kw)
        df = _obr_frame({"small_model": True, "small_model_note": "a note"})
        if kw["periods"] <= 4:
            df["small_model_gdp_pct"] = [-0.107, -0.982]
            df["small_model_inflation_pp"] = [0.0, -0.3]
            df["small_model_bank_rate_pp"] = [1.0, 1.0]
        return df

    monkeypatch.setattr(core, "_import_obr", lambda: fake)
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    monkeypatch.setattr(core, "_OBR_BANK_RATE_PERIODS", 2)
    small = core.obr_shock("R", 1.0)["small_model"]
    assert seen[-1]["periods"] == 2
    assert small["available"] is True
    assert (small["peak_gdp_pct"], small["peak_gdp_pct_period"]) == (-0.982, "2025Q2")
    assert small["peak_inflation_pp"] == -0.3
    out = core.obr_shock("R", 1.0)
    assert (out["peak_pct_gdp"], out["peak_period"]) == (-0.982, "2025Q2")
    assert out["large_model_peak_pct_gdp"] != out["peak_pct_gdp"]
    assert small["note"] == "a note"


def test_obr_default_lengths(monkeypatch):
    from policyengine_macro import core

    seen = []

    def fake(**kw):
        seen.append(kw["periods"])
        raise RuntimeError("stop")

    monkeypatch.setattr(core, "_import_obr", lambda: fake)
    for var, periods in (("R", None), ("CGG", None), ("R", 12)):
        with pytest.raises(RuntimeError, match="stop"):
            core.obr_shock(var, 1.0, periods=periods)
    assert seen == [4, 12, 12]


def test_obr_shock_price_passthrough_is_forwarded_and_labelled(monkeypatch):
    """obr #60/#70: the VAT price overlay is forwarded only when asked for,
    and the payload carries the model's judgement-overlay note and CPI shift
    rather than the default run's "no price channel" note."""
    from policyengine_macro import core

    seen = []

    def fake_run_reform(**kw):
        seen.append(kw)
        return _obr_frame({
            "transmission_note": "CPI is exogenous, so there is no price channel.",
            "price_passthrough_note": "Judgement overlay, not the shipped listing.",
            "price_passthrough_detail": {"cpi_pct_delta": [0.4078, 0.3889, 0.3817]},
        })

    monkeypatch.setattr(core, "_import_obr", lambda: fake_run_reform)
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    out = core.obr_shock("VREC", 2200.0, periods=2, price_passthrough=True)
    assert seen[0]["price_passthrough"] is True
    assert seen[0]["investment_closure"] is False
    assert out["price_passthrough"] is True
    assert "Judgement overlay" in out["price_passthrough_note"]
    assert out["cpi_pct_delta"] == [0.4078, 0.3889]
    assert "transmission_note" not in out
    assert "off by default" in out["caveat"]


@pytest.mark.parametrize(
    ("var", "kwargs", "match"),
    [
        ("CGG", {}, "indirect-tax shock"),
        ("HHDI_ADDFACTOR", {}, "indirect-tax shock"),
        ("VREC", {"investment_closure": True}, "demand closure only"),
    ],
)
def test_obr_shock_refuses_a_misapplied_price_passthrough(monkeypatch, var, kwargs, match):
    """The model defines the overlay only for VREC/TXFUEL under the demand
    closure; the adapter refuses anything else before importing the model."""
    from policyengine_macro import core

    def no_import():
        raise AssertionError("the model was imported for a refused call")

    monkeypatch.setattr(core, "_import_obr", no_import)
    with pytest.raises(ValueError, match=match):
        core.obr_shock(var, 1000.0, periods=2, price_passthrough=True, **kwargs)


def test_price_passthrough_reaches_core_from_the_cli_and_mcp(runner, monkeypatch):
    """Off unless asked for on both surfaces, and forwarded when asked."""
    seen = []

    def fake_obr_shock(**kwargs):
        seen.append(kwargs["price_passthrough"])
        return {"name": "x", "var": "VREC", "shock": 2200.0, "periods": 12,
                "investment_closure": False, "results": [],
                "cumulative_delta_gdp_bn_over_shock_periods": 0.0,
                "peak_pct_gdp": 0.0, "peak_period": "2025Q1"}

    monkeypatch.setattr(core, "obr_shock", fake_obr_shock)
    base = ["obr-shock", "--var", "VREC", "--shock", "2200", "--json"]
    assert runner.invoke(main, base).exit_code == 0
    assert runner.invoke(main, base + ["--price-passthrough"]).exit_code == 0
    assert seen == [False, True]
    schema = _registered_tools()["obr_shock"].inputSchema["properties"]
    assert schema["price_passthrough"]["default"] is False


def test_cli_refuses_a_misapplied_price_passthrough_cleanly(runner):
    """Refused before the model import, so it is fast and needs no stub."""
    res = runner.invoke(
        main, ["obr-shock", "--var", "CGG", "--shock", "1", "--price-passthrough"]
    )
    assert res.exit_code != 0
    assert "Traceback" not in res.output
    assert "indirect-tax shock" in res.output


def test_obr_shock_income_loss_response_is_forwarded_and_labelled(monkeypatch):
    """obr #112: forwarded only when asked for, with the model's own note."""
    from policyengine_macro import core

    seen = []

    def fake_run_reform(**kw):
        seen.append(kw)
        asked = kw.get("income_loss_response")
        return _obr_frame({"income_loss_response_note": "Judgement overlay."} if asked else {})

    monkeypatch.setattr(core, "_import_obr", lambda: fake_run_reform)
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    out = core.obr_shock("HHDI_ADDFACTOR", 1637.5, periods=2, income_loss_response=True)
    assert seen[0]["income_loss_response"] is True
    assert out["income_loss_response"] is True
    assert out["income_loss_response_note"] == "Judgement overlay."
    out = core.obr_shock("HHDI_ADDFACTOR", 1637.5, periods=2)
    assert "income_loss_response" not in seen[1]
    assert "income_loss_response" not in out


@pytest.mark.parametrize(
    ("var", "kwargs", "match"),
    [
        ("CGG", {}, "household income shock"),
        ("VREC", {}, "household income shock"),
        ("HHDI_ADDFACTOR", {"investment_closure": True}, "default closure only"),
    ],
)
def test_obr_shock_refuses_a_misapplied_income_loss_response(monkeypatch, var, kwargs, match):
    from policyengine_macro import core

    def no_import():
        raise AssertionError("the model was imported for a refused call")

    monkeypatch.setattr(core, "_import_obr", no_import)
    with pytest.raises(ValueError, match=match):
        core.obr_shock(var, 1000.0, periods=2, income_loss_response=True, **kwargs)


def test_income_loss_response_reaches_core_from_the_cli_and_mcp(runner, monkeypatch):
    """Off unless asked for on both surfaces, and forwarded when asked."""
    seen = []

    def fake_obr_shock(**kwargs):
        seen.append(kwargs["income_loss_response"])
        return {"name": "x", "var": "HHDI_ADDFACTOR", "shock": 1000.0, "periods": 12,
                "investment_closure": False, "results": [],
                "cumulative_delta_gdp_bn_over_shock_periods": 0.0,
                "peak_pct_gdp": 0.0, "peak_period": "2025Q1"}

    monkeypatch.setattr(core, "obr_shock", fake_obr_shock)
    base = ["obr-shock", "--var", "HHDI_ADDFACTOR", "--shock", "1000", "--json"]
    assert runner.invoke(main, base).exit_code == 0
    assert runner.invoke(main, base + ["--income-loss-response"]).exit_code == 0
    assert seen == [False, True]
    schema = _registered_tools()["obr_shock"].inputSchema["properties"]
    assert schema["income_loss_response"]["default"] is False


def test_cli_help_header_names_every_subcommand():
    # The header said "the OBR emulator and the UK SVAR model" long after
    # FRB/US, HANK, OG-UK and the microsim joined (issue #225).
    from policyengine_macro.cli import main

    header = main.help or ""
    missing = [name for name in main.commands if name not in header]
    assert not missing, f"pe-macro --help header omits {missing}"


def test_obr_shock_forwards_the_residual_warnings_and_spending_legs(monkeypatch):
    """obr #90 sets three more attrs. An MCP caller never sees the frame, so
    a borrowing figure that is not the effect of the spending change must
    say so in the payload."""
    from policyengine_macro import core

    frames = iter([
        _obr_frame({"nominal_consistent_legs": ["PSCE"]}),
        _obr_frame({"subsidy_residual_warning": "LASBHH: subsidies absorb it (#88)"}),
        _obr_frame({"procurement_residual_warning": "LAPR: procurement absorbs it (l.377)"}),
    ])
    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: next(frames))
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")

    legs = core.obr_shock("CGSB", 1000.0, periods=2)
    assert legs["nominal_consistent_legs"] == ["PSCE"]
    assert "subsidy_residual_warning" not in legs
    assert "procurement_residual_warning" not in legs

    subsidy = core.obr_shock("LASBHH", 1000.0, periods=2)
    assert subsidy["subsidy_residual_warning"].startswith("LASBHH")
    assert "procurement_residual_warning" not in subsidy
    assert "nominal_consistent_legs" not in subsidy

    procurement = core.obr_shock("LAPR", 1000.0, periods=2)
    assert "l.377" in procurement["procurement_residual_warning"]
    assert "subsidy_residual_warning" not in procurement


def test_obr_shock_forwards_the_spending_note(monkeypatch):
    """obr #100: the note that says borrowing rises by the shock, and what does
    not respond, travels; so does the fact that the option it names is not offered here."""
    from policyengine_macro import core

    note = "The LATSUB shock is matched on PSCE. LATSUB is a sum companies do not see."
    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: _obr_frame(
        {"nominal_consistent_legs": ["PSCE"], "nominal_consistent_note": note}))
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    out = core.obr_shock("LATSUB", 1000.0, periods=2)
    assert out["nominal_consistent_note"] == f"{note} {core._OBR_NO_OPTION_NOTE}"


def _borrowing_frame(label, figure, split_label=None, split_figure=None):
    df = _obr_frame()
    for column in core._OBR_BORROWING_FIGURES:
        split = column in ("delta_ggnb_m", "delta_cgnb_m", "delta_lanb_m")
        df[column] = split_figure if split and split_label else figure
    df["borrowing_label"], df["borrowing_reason"] = label, f"why {label}"
    df["borrowing_split_label"] = split_label or label
    df["borrowing_split_reason"] = f"why {split_label or label}"
    return df


def _run_with(monkeypatch, df, var="CGG"):
    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: df)
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    return core.obr_shock(var, 1000.0, periods=2)


def test_obr_borrowing_travels_with_its_label(monkeypatch):
    """obr #102: the figures, and beside each one what it is worth."""
    out = _run_with(monkeypatch, _borrowing_frame(
        "accounting_only", 1336.04, "artefact", -5.0), "EMPNIC")
    for row in out["results"]:
        assert row["delta_psnb_m"] == 1336.0
        assert row["borrowing_label"] == "accounting_only"
        assert row["delta_cgnb_m"] == -5.0
        assert row["borrowing_split_label"] == "artefact"
    note = out["borrowing"]
    assert note["reason"] == "why accounting_only"
    assert note["split_reason"] == "why artefact"
    assert "Positive means more borrowing" in note["basis"]
    assert "not zero" in note["basis"]


@pytest.mark.parametrize("label", ["not_modelled", "not_assessed"])
def test_obr_borrowing_the_model_withholds_is_null_and_never_zero(monkeypatch, label):
    out = _run_with(monkeypatch, _borrowing_frame(label, float("nan")), "R")
    for row in out["results"]:
        assert all(row[c] is None for c in core._OBR_BORROWING_FIGURES)
        assert row["borrowing_label"] == label
    json.dumps(out, allow_nan=False)


def test_obr_run_on_a_model_without_borrowing_adds_no_figures(monkeypatch):
    out = _run_with(monkeypatch, _obr_frame())
    assert out["borrowing"] is None
    assert not any("borrowing_label" in row or "delta_psnb_m" in row for row in out["results"])


def test_the_pinned_obr_model_has_the_columns_this_adapter_reads():
    """The installed model, not a stub: a renamed column would drop figures,
    and a new one would be missed."""
    borrowing = pytest.importorskip("obr_macro.borrowing")
    assert set(borrowing.BORROWING_COLUMNS) == {
        *core._OBR_BORROWING_FIGURES, "borrowing_label", "borrowing_reason",
        "borrowing_split_label", "borrowing_split_reason"}
    # The labels /obr/validation#borrowing and the tool's help explain.
    assert set(borrowing.LABELS) == {
        "complete_within_listing", "accounting_only", "artefact",
        "not_modelled", "not_assessed"}


OBR_100_LINES = ("DICGOP", "CGSUBPR", "EUVAT", "GNP4", "LATSUB", "LASUBP",
                 "LASUBPR", "DIPCOP")


def test_the_pinned_obr_model_moves_current_spending_for_the_100_lines():
    """The installed model, not a stub: each line has the PSCE leg and a note
    of its own, and the lines left out carry a reason."""
    reform = pytest.importorskip("obr_macro.reform_analysis")
    for var in OBR_100_LINES:
        assert reform.NOMINAL_SPENDING_LEGS[var] == ("PSCE",), var
        assert reform.CASH_LINE_NOTES[var], var
    for var in ("ECNET", "CGWS", "LAWS", "RCGIM", "RLAIM"):
        assert var not in reform.NOMINAL_SPENDING_LEGS
        assert reform.LINES_WITHOUT_LEG[var], var


def test_obr_shock_without_the_new_attrs_adds_no_keys(monkeypatch):
    """Before the re-pin the model sets none of the obr #90 warnings; the
    adapter must not invent them or fail on their absence."""
    from policyengine_macro import core

    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: _obr_frame())
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")
    out = core.obr_shock("CGG", 1000.0, periods=2)
    for key in ("subsidy_residual_warning", "procurement_residual_warning",
                "nominal_consistent_legs", "nominal_consistent_note",
                "la_borrowing_identity",
                "la_borrowing_note", "investment_total_warning",
                "procurement_offset_note", "procurement_offset_m"):
        assert key not in out


def test_obr_shock_forwards_the_borrowing_aggregate_labels(monkeypatch):
    """obr #95 sets five more attrs saying which borrowing aggregate a shock
    moved. la_borrowing_identity is a bool whose False is the informative
    value, so it must travel when the model sets it either way."""
    from policyengine_macro import core

    frames = iter([
        _obr_frame({
            "la_borrowing_identity": True,
            "la_borrowing_note": "LANB solved from l.526 without KGLAPC",
            "procurement_offset_note": "CGP offsets pay (l.377)",
            "procurement_offset_m": {"CGP": [-250.0, -251.04, -252.0],
                                     "LAWS": [71.0, 71.0, 71.0]},
        }),
        _obr_frame({
            "la_borrowing_identity": False,
            "la_borrowing_note": "LANB held on its data path",
            "investment_total_warning": "CGIPS: PSNI held (l.520)",
        }),
    ])
    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: next(frames))
    monkeypatch.setattr(core, "_obr_window_end", lambda periods: "2025Q2")

    nics = core.obr_shock("EMPNIC", 1000.0, periods=2)
    assert nics["la_borrowing_identity"] is True
    assert "KGLAPC" in nics["la_borrowing_note"]
    assert "l.377" in nics["procurement_offset_note"]
    # Trimmed to the reported rows, like the other per-quarter lists.
    assert nics["procurement_offset_m"] == {"CGP": [-250.0, -251.0],
                                            "LAWS": [71.0, 71.0]}
    assert "investment_total_warning" not in nics

    invest = core.obr_shock("CGIPS", 1000.0, periods=2)
    assert invest["la_borrowing_identity"] is False
    assert "data path" in invest["la_borrowing_note"]
    assert "PSNI" in invest["investment_total_warning"]
    assert "procurement_offset_note" not in invest
    assert "procurement_offset_m" not in invest


def _published_frame(available=True):
    import pandas as pd

    n = 12
    df = pd.DataFrame({
        "period": [f"{2025 + q // 4}Q{q % 4 + 1}" for q in range(n)],
        "delta_gdp_bn": [1.0] * n, "pct_gdp": [0.1] * n,
        "delta_cons_m": [0.0] * n, "delta_if_m": [0.0] * n,
    })
    if available:
        df["obr_published_multiplier"] = [0.45] * 4 + [0.42] * 4 + [0.29] * 4
        df["obr_published_gdp_m"] = [450.0] * 4 + [420.0] * 4 + [290.0] * 4
        df["obr_published_pct_gdp"] = [0.06] * 4 + [0.05] * 4 + [0.04] * 4
        df.attrs.update(obr_published_effect=True, obr_published_effect_row="public services",
                        obr_published_effect_note="not a result of this model")
    else:
        df.attrs.update(obr_published_effect=False,
                        obr_published_effect_off_reason="no row fits")
    return df


def test_obr_published_effect_comes_before_the_models_rows(monkeypatch):
    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: _published_frame())
    out = core.obr_shock("CGG", 1000)
    block = out["obr_published"]
    assert block["available"] and block["first_four_quarters_delta_gdp_bn"] == 1.8
    assert block["cumulative_delta_gdp_bn_over_shock_periods"] == 4.64
    assert out["cumulative_delta_gdp_bn_over_shock_periods"] == 12.0
    keys = list(out)
    assert keys.index("obr_published") < keys.index("results")


def test_obr_published_effect_says_why_there_is_none(monkeypatch):
    monkeypatch.setattr(core, "_import_obr", lambda: lambda **kw: _published_frame(False))
    assert core.obr_shock("TCPRO", 0.01)["obr_published"] == {
        "available": False, "reason": "no row fits"}


def test_obr_row_reaches_the_model_only_when_given(monkeypatch):
    calls = []

    def fake(**kw):
        calls.append(kw)
        return _published_frame()

    monkeypatch.setattr(core, "_import_obr", lambda: fake)
    core.obr_shock("HHDI_ADDFACTOR", 1000)
    core.obr_shock("HHDI_ADDFACTOR", 1000, obr_row="welfare")
    assert "obr_row" not in calls[0] and calls[1]["obr_row"] == "welfare"


@pytest.mark.parametrize("reform, row", [
    ({"gov.hmrc.income_tax.rates.uk[0].rate": 0.21}, "tax"),
    ({"gov.hmrc.national_insurance.class_1.rates.employee.main": 0.09}, "tax"),
    ({"gov.dwp.universal_credit.standard_allowance.amount.SINGLE_OLD": 420}, "welfare"),
    ({"gov.hmrc.child_benefit.amount.eldest": 30}, "welfare"),
    ({"gov.hmrc.national_insurance.class_1.rates.employer": 0.16}, None),
    ({"gov.hmrc.national_insurance.class_1.thresholds.secondary_threshold": 100}, None),
    ({"gov.contrib.something": 1}, None),
    ({"gov.hmrc.income_tax.rates.uk[0].rate": 0.21,
      "gov.hmrc.child_benefit.amount.eldest": 30}, None),
])
def test_reform_gets_an_obr_row_only_when_it_is_clear(reform, row):
    got, reason = core.obr_row_for_reform(reform)
    assert got == row and (reason is None) == (row is not None)
