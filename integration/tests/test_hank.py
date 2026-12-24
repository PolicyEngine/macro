"""Tests for the US HANK adapters.

Mirrors tests/test_frbus.py: fast contract tests cover the catalogue,
metadata, argument validation and the reform-bridge refusal without importing
the model package; everything that needs a real solve is marked `slow` (run
with `--runslow`) and additionally skipped when `us_hank` is unavailable.

The slow tests assert signs and qualitative properties, not exact floats: the
model is a partial replication of Auclert, Bardóczy, Rognlie & Straub
(Econometrica 2021) and its own repo gates magnitudes; these tests catch a
sign flip, a dead cache, or a mislabeled series in OUR adapter.
"""

from __future__ import annotations

import pytest

from policyengine_macro import core


def _hank_available() -> bool:
    try:
        import us_hank  # noqa: F401
    except Exception:
        return False
    return True


requires_hank = pytest.mark.skipif(
    not _hank_available(),
    reason="us_hank (pip install us-hank-model) is required",
)


# ---------------------------------------------------------------------------
# Fast tests: catalogue, metadata and argument validation. No solve.
# ---------------------------------------------------------------------------

def test_shock_catalogue_documents_units_for_every_kind():
    kinds = core.hank_list_shocks()
    assert {k["kind"] for k in kinds} == {
        "monetary", "fiscal_spending", "productivity"
    }
    for entry in kinds:
        assert entry["input"]
        assert entry["description"]
        assert entry["units"], f"{entry['kind']} has no documented units"
        assert isinstance(entry["typical_size"], (int, float))
        assert set(entry["variants"]) <= set(core.HANK_VARIANTS)


def test_shock_catalogue_returns_copies():
    core.hank_list_shocks()[0]["units"] = "corrupted"
    assert core.hank_list_shocks()[0]["units"] != "corrupted"


def test_unknown_kind_is_rejected_and_explains_the_endogenous_tax():
    """The silent-fabrication trap: there is no transfer/tax-rate instrument
    in the DAG, so asking for one must raise with the reason, not guess."""
    with pytest.raises(ValueError, match="endogenous"):
        core.hank_shock(kind="transfer", size=0.01)


def test_fiscal_shock_is_refused_in_the_one_asset_variant():
    with pytest.raises(ValueError, match="two_asset"):
        core.hank_shock(kind="fiscal_spending", size=0.01, variant="one_asset")


def test_fiscal_spending_requires_an_explicit_persistence():
    """us-hank-model #5: the multiplier is 0.175 at 0.8 and 0.075 at 0.9, so
    the hosted tool must not choose one silently. Raised before any solve."""
    with pytest.raises(ValueError, match="persistence is required"):
        core.hank_shock(kind="fiscal_spending", size=0.01)
    with pytest.raises(ValueError, match="persistence is required"):
        core.hank_shock_incidence(kind="fiscal_spending", size=0.01)


def test_other_kinds_keep_the_default_persistence():
    assert core._hank_persistence("monetary", None) == 0.61
    assert core._hank_persistence("productivity", None) == 0.9
    assert core._hank_persistence("fiscal_spending", 0.8) == 0.8


def test_monetary_default_is_the_models_reference_persistence():
    us_hank = pytest.importorskip("us_hank")
    assert (core.HANK_DEFAULT_PERSISTENCE["monetary"]
            == us_hank.REFERENCE_MONETARY_PERSISTENCE)


def test_unknown_variant_is_rejected():
    with pytest.raises(ValueError, match="variant must be one of"):
        core.hank_shock(kind="monetary", size=-0.0025, variant="three_asset")


@pytest.mark.parametrize("kwargs", [
    {"persistence": 1.0},
    {"persistence": -0.1},
    {"horizon": 0},
    {"horizon": core.HANK_T + 1},
])
def test_invalid_windows_and_persistence_are_rejected(kwargs):
    with pytest.raises(ValueError):
        core.hank_shock(kind="monetary", size=-0.0025, **kwargs)


def test_distribution_is_refused_for_the_one_asset_variant():
    with pytest.raises(ValueError, match="two_asset"):
        core.hank_shock(kind="monetary", size=-0.0025, variant="one_asset",
                        include_distribution=True)


def test_summary_reports_honest_framing_without_a_solve():
    summary = core.hank_summary()
    framing = summary["framing"].lower()
    for claim in ("replication", "magnitudes are not validated",
                  "stylized shocks", "not a forecaster", "first-order"):
        assert claim in framing, f"framing must state: {claim}"
    assert "Econometrica 2021" in summary["upstream"]
    assert "replication suite" in summary["validation"]["suite"]
    assert "endogenous" in summary["no_tax_or_transfer_instrument"]
    assert summary["provenance"]["model_id"] == "us-hank"


def test_summary_states_there_is_no_reform_bridge():
    assert "NONE" in core.hank_summary()["reform_bridge"]


def test_score_reform_refuses_hank_and_names_the_alternative():
    """SCOPE GUARD: the model scores stylized shocks, not tax reforms, so
    score_reform must never quietly return a number for model='hank'."""
    with pytest.raises(ValueError) as excinfo:
        core.score_reform(
            country="us",
            reform={"gov.irs.credits.ctc.amount.base[0].amount": 3000},
            model="hank",
        )
    message = str(excinfo.value)
    assert "hank_shock" in message
    assert "no mapping exists" in message


def test_score_reform_rejects_hank_even_with_junk_other_arguments():
    with pytest.raises(ValueError, match="hank_shock"):
        core.score_reform(country=None, reform=None, model="us-hank")


def test_hank_is_not_in_the_supported_score_models():
    assert "hank" not in core.SCORE_MODELS
    assert "hank" in core.SCORE_MODELS_WITHOUT_REFORM_BRIDGE
    assert "us-hank" in core.SCORE_MODELS_WITHOUT_REFORM_BRIDGE


# ---------------------------------------------------------------------------
# Slow tests: real solves. These are the deployment gates.
# ---------------------------------------------------------------------------

@pytest.mark.slow
@requires_hank
def test_monetary_easing_is_expansionary_with_the_documented_shape():
    """A -0.0025 AR(1) easing of the Taylor-rule intercept (25bp per quarter;
    the policy rate moves less) must raise output, consumption, investment and
    inflation, and the reported r deviation must be negative on impact."""
    res = core.hank_shock(kind="monetary", size=-0.0025, persistence=0.6)

    assert res["variant"] == "two_asset"
    assert "warning" not in res, res.get("warning")
    assert len(res["results"]) == core.HANK_DEFAULT_HORIZON
    assert res["shock_input"] == "rstar"
    # tax (the budget-balancing labour tax) is returned for every kind since
    # us-hank-model 58353e5; i is the Taylor-rule outcome, which the model
    # returns itself from 30db9a4 (us-hank-model #21) and the adapter read
    # from the Jacobian before that.
    assert set(res["series_meaning"]) == {
        "Y", "C", "I", "pi", "r", "w", "N", "tax", "i",
        "labour_income_post_tax"}
    # The intercept falls 25bp a quarter; the policy rate the rule sets falls
    # by less (us-hank-model #18 pins -0.1316pp at persistence 0.61).
    assert -0.25 < res["results"][0]["i"] < 0

    first = res["results"][0]
    assert first["Y"] > 0, "an easing must be expansionary on impact"
    assert first["pi"] > 0, "an easing must raise inflation on impact"
    # Ground-truth direction checks for the w/N series feeding the incidence
    # bridge: higher demand raises labor and the real wage on impact, and
    # under a standard production function the labor response must not be
    # dwarfed by output (N moves with Y, not orders of magnitude below it).
    assert first["N"] > 0, "an easing must raise labor on impact"
    assert first["w"] > 0, "an easing must raise the real wage on impact"
    assert first["N"] > 0.1 * first["Y"]
    assert res["peaks"]["Y"]["value"] > 0
    assert res["peaks"]["C"]["value"] > 0
    assert res["peaks"]["I"]["value"] > 0
    # The shock path itself must be reported and decay geometrically.
    assert first["shock"] == pytest.approx(-0.0025)
    assert res["results"][1]["shock"] == pytest.approx(-0.0025 * 0.6)


@pytest.mark.slow
@requires_hank
def test_fiscal_spending_raises_output_but_crowds_out_consumption_channel():
    """A tax-financed G expansion must raise Y on impact; and because it is
    implicitly financed by the endogenous labor tax, the output response must
    exceed the consumption response (no free-lunch transfer)."""
    res = core.hank_shock(kind="fiscal_spending", size=0.01, persistence=0.7)
    first = res["results"][0]
    assert first["Y"] > 0
    assert first["Y"] > first["C"]


@pytest.mark.slow
@requires_hank
def test_responses_are_linear_in_the_shock_size():
    """The adapter promises first-order IRFs; doubling the size must exactly
    double every response (this also proves the cached jacobian is reused)."""
    one = core.hank_shock(kind="monetary", size=-0.0025, persistence=0.6)
    two = core.hank_shock(kind="monetary", size=-0.0050, persistence=0.6)
    # abs tolerance: reported values are rounded to 6 decimal places, so the
    # doubled value can differ by up to 2 units in the last place.
    assert two["results"][0]["Y"] == pytest.approx(
        2 * one["results"][0]["Y"], abs=2e-6
    )


@pytest.mark.slow
@requires_hank
def test_steady_state_and_jacobian_are_cached_per_variant():
    core._HANK_CACHE.clear()
    core.hank_shock(kind="monetary", size=-0.0025)
    assert len(core._HANK_CACHE) == 1
    core.hank_shock(kind="productivity", size=0.01)
    assert len(core._HANK_CACHE) == 1, "same variant re-solved"


@pytest.mark.slow
@requires_hank
def test_one_asset_variant_reports_no_investment_series():
    res = core.hank_shock(kind="monetary", size=-0.0025, variant="one_asset",
                          horizon=8)
    assert "I" not in res["results"][0]
    assert set(res["series_meaning"]) == {"Y", "C", "pi", "r", "w", "N"}
    assert len(res["results"]) == 8


@pytest.mark.slow
@requires_hank
def test_distributional_block_is_coherent_and_labelled_first_order():
    res = core.hank_shock(kind="monetary", size=-0.0025,
                          include_distribution=True)
    d = res["distributional"]
    assert "FIRST-ORDER" in d["note"]

    mpc = d["mpc_by_liquid_quartile"]
    assert set(mpc) == {"Q1", "Q2", "Q3", "Q4"}
    # MPCs fall with liquid wealth: the poorest quartile must have the
    # highest MPC — the economic point of a HANK model.
    assert mpc["Q1"] > mpc["Q4"]
    assert 0 < d["aggregate_quarterly_mpc_liquid"] < 1
    assert 0 < d["hand_to_mouth_share"] < 1
    # us-hank-model #17: the behavioural count beside the liquid-wealth one,
    # passed through with the windfall it was measured out of.
    high = d["high_mpc_share"]
    assert 0 <= high["share"] < d["hand_to_mouth_share"]
    assert high["mpc_threshold"] == 0.25
    assert high["windfall_frac_of_quarterly_income"] > 0
    assert "liquid wealth" in high["note"]

    dc = d["impact_consumption_response_pct_by_wealth_quartile"]
    assert set(dc) == {"Q1", "Q2", "Q3", "Q4"}
    # The easing is expansionary, and the high-MPC (poor) quartile responds
    # by more than the wealthy one under the first-order allocation.
    assert dc["Q1"] > dc["Q4"]


def test_tax_financing_path_is_surfaced_when_the_package_returns_it(monkeypatch):
    """us_hank.model.shock returns 'tax' (the labour-tax financing of a G
    shock); the adapter used to drop it because HANK_HEADLINE had no entry."""
    import types

    import numpy as np

    T = core.HANK_T
    irf = {v: np.full(T, 0.1) for v in ("Y", "C", "I", "pi", "r", "tax")}
    irf.update(shock=np.full(T, 0.01), shock_input="G")
    fake = types.SimpleNamespace(shock=lambda *a, **k: dict(irf))
    monkeypatch.setattr(core, "_hank_module", lambda variant: fake)
    monkeypatch.setattr(core, "_hank_solved", lambda variant: ({}, {}))
    res = core.hank_shock("fiscal_spending", 0.01, persistence=0.9, horizon=4)
    assert "tax" in res["series_meaning"]
    assert "pp" in res["series_meaning"]["tax"]
    assert res["results"][0]["tax"] == 0.1


def test_policy_rate_is_read_from_the_jacobian_not_assumed(monkeypatch):
    """The monetary shock moves the Taylor-rule intercept; the rate the rule
    sets (i) is a different number, so the adapter returns it as a series in
    pp (x100 of the Jacobian response), and omits it when the Jacobian has
    no i."""
    import types

    import numpy as np

    T = core.HANK_T
    shock = 0.0025 * 0.9 ** np.arange(T)
    irf = {v: np.full(T, 0.1) for v in ("Y", "C", "pi", "r")}
    irf.update(shock=shock, shock_input="rstar")
    fake = types.SimpleNamespace(shock=lambda *a, **k: dict(irf))
    monkeypatch.setattr(core, "_hank_module", lambda variant: fake)

    G = {"i": {"rstar": 0.5 * np.eye(T)}}
    monkeypatch.setattr(core, "_hank_solved", lambda variant: ({}, G))
    res = core.hank_shock("monetary", 0.0025, persistence=0.9, horizon=4)
    assert res["results"][0]["i"] == pytest.approx(0.125)
    assert "not the intercept shock" in res["series_meaning"]["i"]

    monkeypatch.setattr(core, "_hank_solved", lambda variant: ({}, {}))
    res = core.hank_shock("monetary", 0.0025, persistence=0.9, horizon=4)
    assert "i" not in res["series_meaning"]


def test_high_mpc_share_is_passed_through_with_its_windfall():
    block = core._hank_high_mpc_share({"high_mpc_share": {
        "share": 0.001234, "mpc_threshold": 0.25,
        "windfall_frac_of_quarterly_income": 0.25}})["high_mpc_share"]
    assert block["share"] == 0.0012
    assert block["windfall_frac_of_quarterly_income"] == 0.25
    assert core._hank_high_mpc_share({}) == {}


def test_monetary_and_tfp_units_are_stated_per_quarter_and_in_tfp_terms():
    """Issue #211: -0.0025 is -25bp per QUARTER (~-100bp annualised), and
    0.01 of Z is ~2.1% TFP, not 1%."""
    from policyengine_macro import mcp_server

    units = core._HANK_KIND_INDEX["monetary"]["units"]
    assert "annualised" in units and "-0.000625" in units
    doc = mcp_server.hank_shock.__doc__
    assert "2.1% TFP" in doc and "1% TFP)" not in doc
    assert "annualised" in doc


def test_monetary_text_says_when_an_easing_raises_the_policy_rate():
    """us-hank-model #22: above a persistence of about 0.75 a two_asset
    easing raises the policy rate on impact. The default is 0.61 since 24 Dec
    2026, below that point, but a caller can still ask for 0.9, so the
    catalogue and the tool docstring must keep saying so, and must not still
    call the response at 0.9 unpinned."""
    from policyengine_macro import mcp_server

    assert core.HANK_DEFAULT_PERSISTENCE == {"monetary": 0.61, "productivity": 0.9}
    units = " ".join(core._HANK_KIND_INDEX["monetary"]["units"].split())
    doc = " ".join(mcp_server.hank_shock.__doc__.split())
    for text in (units, doc):
        assert "us-hank-model #22" in text
        assert "0.75" in text and "0.61" in text and "0.9" in text
        assert "ex-ante real rate falls" in text
    assert "RAISES the policy rate" in units
    assert "raises the policy rate" in doc
    assert "not pinned at other" not in doc


def test_tfp_units_are_scoped_to_the_variant():
    """Z_ss is 0.468 in two_asset but 1 in one_asset (sequence_jacobian's
    one-asset example calibrates Z = 1), so "0.01 ~ 2.1% TFP" must not be
    stated for both variants."""
    from policyengine_macro import mcp_server

    units = core._HANK_KIND_INDEX["productivity"]["units"]
    assert "two_asset" in units and "one_asset" in units
    doc = mcp_server.hank_shock.__doc__
    assert "one_asset steady-state" in doc


def test_distribution_ships_the_mpc_windfall_and_htm_definition(monkeypatch):
    """Issue #245: an MPC is only meaningful with the windfall it was
    measured out of, and the hand-to-mouth share with its threshold and the
    zero-liquid atom that drives it."""
    import types

    import numpy as np

    T = core.HANK_T
    irf = {v: np.full(T, 0.1) for v in ("Y", "C", "I", "pi", "r")}
    irf.update(shock=np.full(T, -0.0025), shock_input="rstar")
    fake = types.SimpleNamespace(shock=lambda *a, **k: dict(irf))
    quartiles = {"Q1": 0.2, "Q2": 0.05, "Q3": 0.02, "Q4": 0.01}
    distributional = types.SimpleNamespace(
        summary=lambda ss: {
            "aggregate_quarterly_mpc_liquid": 0.0581,
            "mpc_by_liquid_quartile": quartiles,
            "hand_to_mouth_share": 0.537,
            "mpc_windfall_frac_of_quarterly_income": 0.25,
            "mpc_windfall_model_units": 0.106,
            "mean_quarterly_labour_income": 0.425,
            "hand_to_mouth_breakdown": {"threshold": 0.05, "constrained_share": 0.512},
        },
        consumption_response_by_wealth_quantile=lambda ss, irf: dict(quartiles),
    )
    monkeypatch.setattr(core, "_hank_module", lambda variant: fake)
    monkeypatch.setattr(core, "_hank_solved", lambda variant: ({}, {}))
    monkeypatch.setattr(core, "_import_us_hank", lambda: (None, None, None, distributional))

    d = core.hank_shock("monetary", -0.0025, horizon=4, include_distribution=True)["distributional"]
    assert d["aggregate_quarterly_mpc_liquid"] == 0.0581
    w = d["mpc_windfall"]
    assert w["frac_of_mean_quarterly_post_tax_labour_income"] == 0.25
    assert w["model_units"] == 0.106
    assert w["approx_usd_per_household"] == 6100  # 0.106 x $58,000, to $100
    assert "0.15-0.25" in w["note"]
    h = d["hand_to_mouth_definition"]
    assert h["liquid_threshold_model_units"] == 0.05
    assert h["constrained_share_at_zero_liquid"] == 0.512


def test_validation_text_does_not_claim_irf_magnitudes_are_validated():
    """Issue #245: magnitudes are regression pins, not checks against ABRS."""
    suite = core.hank_summary()["validation"]["suite"]
    assert "not checks against the paper" in suite
    assert "magnitudes against" not in suite
    assert "ex-post" in core.HANK_HEADLINE["r"].lower()
