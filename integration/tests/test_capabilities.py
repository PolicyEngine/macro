from policyengine_macro import capabilities


def test_registry_has_exact_integrated_models():
    assert set(capabilities.MODELS) == {
        "pe-microsim", "obr-macro", "boe-svar", "frb-us", "us-hank", "og-uk",
        "og+microsim",
    }


def test_og_is_uk_only_and_experimental():
    og = capabilities.get_status("og-uk")
    assert og["geography"] == ["uk"]
    assert "research prototype" in og["status"]


def test_router_refuses_unsupported_mapping():
    result = capabilities.recommend("forecast", country="us")
    assert result["primary_model"] is None
    assert result["warning"]


def test_router_selects_distribution_model():
    result = capabilities.recommend(
        "policy_reform", country="uk", needs_distribution=True
    )
    assert result["primary_model"] == "pe-microsim"


def test_every_model_declares_adapter_acceptance_metadata():
    capabilities.validate_registry()
    for model in capabilities.list_capabilities():
        assert model["inputs"]
        assert model["outputs"]
        assert model["data_vintage"]
        assert model["cannot_answer"]


def test_quality_contract_separates_fidelity_from_economic_evidence():
    obr = capabilities.get_status("obr-macro")["quality"]
    svar = capabilities.get_status("boe-svar")["quality"]
    frbus = capabilities.get_status("frb-us")["quality"]

    assert set(obr) == capabilities.QUALITY_DIMENSIONS
    assert obr["predictive_validation"]["level"] == "weak"
    assert svar["identification_robustness"]["level"] == "moderate"
    assert frbus["implementation_fidelity"]["level"] == "strong"
    # Exact internal checks are not enough for "strong": the paper's own
    # results must be reproduced too (issue #227).
    hank = capabilities.get_status("us-hank")["quality"]
    assert svar["implementation_fidelity"]["level"] == "moderate"
    assert hank["implementation_fidelity"]["level"] == "moderate"
    assert frbus["predictive_validation"]["level"] == "not_assessed"


def test_quality_assessments_are_explanatory_not_numeric_scores():
    for model in capabilities.list_capabilities():
        for assessment in model["quality"].values():
            assert assessment["level"] in capabilities.QUALITY_LEVELS
            assert assessment["evidence"]
            assert assessment["next_gate"]
            assert "score" not in assessment


def test_distribution_routing_keeps_dynamic_member():
    """Reverting the needs_distribution filter to pe-microsim-only must
    fail here, not pass silently."""
    rec = capabilities.recommend(
        "policy_reform", country="uk", needs_distribution=True
    )
    assert "og+microsim" in rec["candidate_models"]


def test_every_model_has_a_real_evidence_assessment():
    """No model may ship the auto-filled placeholder quality entry.

    MODEL_QUALITY originally covered three macro models, and every other
    member fell through to a generated block of `not_assessed` dimensions
    whose evidence string read "Outside the scope of the current three-model
    audit." That is a placeholder, not an assessment — but `get_status` and
    `list_capabilities` serve it in the same shape as a real one, so a
    consumer could not tell a considered "not_applicable" from an unexamined
    gap. Four of the eight models were in that state, including the one the
    site leads with.

    not_applicable and a reasoned not_assessed are both legitimate: a
    microsimulation has no forecast error, and frb-us honestly records that
    no forecast evaluation has been run here and names the one that would
    settle it. What is not acceptable is the generated fallback text, which
    asserts nothing while being served in the same shape as a judgement.
    """
    PLACEHOLDER = "No evidence review has been completed"
    for model_id in capabilities.MODELS:
        assert model_id in capabilities.MODEL_QUALITY, (
            f"{model_id} has no MODEL_QUALITY entry and would fall back to "
            "the placeholder"
        )
        entry = capabilities.MODEL_QUALITY[model_id]
        assert set(entry) == capabilities.QUALITY_DIMENSIONS, (
            f"{model_id} is missing dimensions: "
            f"{sorted(capabilities.QUALITY_DIMENSIONS - set(entry))}"
        )
        for dimension, judgement in entry.items():
            assert judgement["level"] in capabilities.QUALITY_LEVELS, (
                f"{model_id}.{dimension}: {judgement['level']!r} is not a "
                f"recognised level"
            )
            # not_assessed is a legitimate verdict when it is reasoned:
            # frb-us records that no forecast evaluation is published here
            # and names the run that would change it. What is forbidden is
            # the generated fallback, which asserts nothing and is
            # indistinguishable from a real judgement in the served payload.
            assert PLACEHOLDER not in judgement["evidence"], (
                f"{model_id}.{dimension} carries the placeholder evidence "
                "string — write the review, or record the level with a "
                "reason specific to this model"
            )
            if judgement["level"] == "not_assessed":
                assert judgement["next_gate"].strip(), (
                    f"{model_id}.{dimension} is not_assessed with no "
                    "next_gate, so nothing says what would settle it"
                )
            assert judgement["evidence"].strip(), (
                f"{model_id}.{dimension} has an empty evidence string"
            )


def test_public_site_names_resolve_through_the_api():
    """A name the site publishes must work in the API the site documents.

    site_id was added so pages render one name per model, but the alias was
    one-directional: every page said `psl-og` while `get_status("psl-og")`
    raised, and the error listed only registry keys — so a reader who took the
    documented name into the documented tool got a hard failure with nothing
    connecting the two. Resolution now goes both ways, and the returned
    model_id is the registry key, so a caller who passed a site name learns
    the contract id.
    """
    for site_name, expected_key in capabilities.SITE_ID_TO_KEY.items():
        assert capabilities.get_status(site_name)["model_id"] == expected_key
        assert capabilities.get_status(expected_key)["model_id"] == expected_key

    try:
        capabilities.get_status("not-a-model")
    except ValueError as error:
        message = str(error)
        assert "og-uk" in message and "psl-og" in message, message
    else:
        raise AssertionError("an unknown model_id must raise")


def test_router_rejects_unknown_question_type_with_the_valid_list():
    import pytest

    with pytest.raises(ValueError, match="economic_shock"):
        capabilities.recommend("shock", country="uk")


def test_router_normalises_case_and_whitespace():
    assert capabilities.recommend(" Economic_Shock ", "US")["candidate_models"] == [
        "frb-us", "us-hank",
    ]


def test_router_warning_names_the_missing_country():
    rec = capabilities.recommend("forecast", country="fr")
    assert rec["primary_model"] is None
    assert "'fr'" in rec["warning"]


def test_mcp_docstring_lists_every_question_type():
    from policyengine_macro import mcp_server

    doc = mcp_server.recommend_model.__doc__
    for q in capabilities.question_types():
        assert q in doc, q


def test_distributional_shock_warning_names_the_experimental_incidence_tools():
    from policyengine_macro.capabilities import recommend

    us = recommend("economic_shock", country="us", needs_distribution=True)
    assert us["candidate_models"] == [] and us["primary_model"] is None
    assert "Do not infer a mapping" in us["warning"]
    assert "frbus_shock_incidence" in us["warning"]
    assert "hank_shock_incidence" in us["warning"]
    uk = recommend("economic_shock", country="uk", needs_distribution=True)
    assert "incidence" not in uk["warning"]


def test_experimental_incidence_tools_are_published_tools_of_registered_models():
    import importlib.util
    from pathlib import Path
    from policyengine_macro.capabilities import EXPERIMENTAL_INCIDENCE_TOOLS, MODELS

    spec = importlib.util.spec_from_file_location(
        "tool_surface", Path(__file__).with_name("tool_surface.py"))
    surface = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(surface)
    assert set(EXPERIMENTAL_INCIDENCE_TOOLS.values()) <= surface.GOLDEN_TOOLS
    assert set(EXPERIMENTAL_INCIDENCE_TOOLS) <= set(MODELS)


def test_horizon_is_deprecated_and_never_routes():
    """macro #210: the argument stays in the schema so no caller breaks, but
    a caller who passes it is told it did nothing."""
    import pytest

    plain = capabilities.recommend("economic_shock", country="us")
    assert "horizon_note" not in plain
    assert plain["horizon"] is None
    for value in ("long run", "next four quarters", "short_run"):
        with pytest.warns(DeprecationWarning, match="deprecated and ignored"):
            got = capabilities.recommend(
                "economic_shock", country="us", horizon=value
            )
        assert got["horizon"] == value
        assert got["horizon_note"] == capabilities.HORIZON_DEPRECATION_NOTE
        # The note is not a "no model" warning, and the routing is unchanged.
        assert got["warning"] is None
        assert got["candidate_models"] == plain["candidate_models"]
        assert all(d["horizon"] for d in got["details"])


def test_recommend_model_tool_keeps_horizon_in_its_schema():
    import asyncio
    import pytest
    from policyengine_macro import mcp_server

    tools = {t.name: t for t in asyncio.run(mcp_server.mcp.list_tools())}
    props = tools["recommend_model"].inputSchema["properties"]
    assert "horizon" in props
    assert "horizon" not in tools["recommend_model"].inputSchema.get("required", [])
    assert "deprecated" in tools["recommend_model"].description
    with pytest.warns(DeprecationWarning):
        out = mcp_server.recommend_model("forecast", country="uk", horizon="long_run")
    assert out["primary_model"] and "horizon_note" in out
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert "horizon_note" not in mcp_server.recommend_model("forecast", country="uk")


def test_public_code_versions_match_model_dependencies():
    import tomllib
    from pathlib import Path

    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())
    deps = project["project"]["optional-dependencies"]["models"]
    for model, repo in {
        "obr-macro": "PolicyEngine/obr-macroeconomic-model",
        "boe-svar": "PolicyEngine/boe-var-model",
        "frb-us": "PolicyEngine/us-frb-model",
        "us-hank": "PolicyEngine/us-hank-model",
    }.items():
        version = capabilities.get_status(model)["code_version"]
        assert version["kind"] == "commit"
        assert version["repo"] == repo
        assert any(dep.endswith(f"/{repo}@{version['ref']}") for dep in deps)
    package = capabilities.get_status("pe-microsim")["code_version"]
    assert package["kind"] == "package"
    assert f"policyengine[models]=={package['ref']}" in deps
    assert capabilities.get_status("psl-og")["code_version"] == {
        "kind": "local", "ref": None
    }
    assert not any(dep.startswith("oguk") for dep in deps)
