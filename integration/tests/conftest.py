"""Shared pytest configuration for the policyengine-macro integration tests.

Tests marked `slow` run a real model estimation/solve or a full PolicyEngine
import (seconds to many minutes). They are skipped by default so a plain
`pytest` run stays fast and CI-friendly; run them with `pytest --runslow`.
Mirrors the OBR emulator repo's tests/conftest.py.

The live-deployment tests in test_remote_mcp.py are gated separately by the
POLICYENGINE_MACRO_REMOTE_TESTS environment variable.

Tests that read a household with a country model's own variable types ask for
the `us_system` or `uk_system` fixture. They are skipped where that model is
not installed, unless POLICYENGINE_MACRO_REQUIRE_PE=1. That setting also turns
any skip for a missing model into a failure: ten FRB/US tests skipped in every
CI job until 24 Dec 2026 and nothing showed it.
"""

import importlib.util
import os
import re

import pytest

COUNTRY_MODELS = {
    "us_system": "policyengine_us",
    "uk_system": "policyengine_uk",
}


def pytest_addoption(parser):
    parser.addoption(
        "--runslow",
        action="store_true",
        default=False,
        help="also run slow tests (real model estimation/solve/import)",
    )


def pytest_collection_modifyitems(config, items):
    if os.environ.get("POLICYENGINE_MACRO_REQUIRE_PE") != "1":
        for fixture, model in COUNTRY_MODELS.items():
            if importlib.util.find_spec(model) is not None:
                continue
            missing = pytest.mark.skip(reason=f"{model} is not installed")
            for item in items:
                if fixture in getattr(item, "fixturenames", ()):
                    item.add_marker(missing)
    if config.getoption("--runslow"):
        return
    skip = pytest.mark.skip(reason="slow test; use --runslow")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)


# Never installed by the [models] extra: DEFINE-UK's upstream has no licence,
# and OG-UK runs locally only.
_LOCAL_ONLY = re.compile(r"define_uk|oguk")
_MISSING_MODEL = re.compile(r"could not import|not importable|not installed|is required")


def missing_model_skip(reason: str) -> bool:
    """True for a skip that means a model the CI jobs install is absent."""
    return bool(_MISSING_MODEL.search(reason)) and not _LOCAL_ONLY.search(reason)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not report.skipped or os.environ.get("POLICYENGINE_MACRO_REQUIRE_PE") != "1":
        return
    skip = report.longrepr
    reason = skip[2] if isinstance(skip, tuple) else str(skip)
    if missing_model_skip(reason):
        report.outcome = "failed"
        report.longrepr = f"POLICYENGINE_MACRO_REQUIRE_PE=1, but this test would skip: {reason}"
