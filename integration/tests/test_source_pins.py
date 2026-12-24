"""Deployment source revisions must be exact and synchronized."""

import ast
from pathlib import Path
import re

import pytest


INTEGRATION = Path(__file__).resolve().parents[1]
PIN_NAMES = (
    "OBR_REVISION",
    "BOE_REVISION",
    "FRB_REVISION",
    "HANK_REVISION",
)


def _modal_pins() -> dict[str, str]:
    tree = ast.parse((INTEGRATION / "modal_app.py").read_text())
    pins: dict[str, str] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if (
            isinstance(target, ast.Name)
            and target.id in PIN_NAMES
            and isinstance(node.value, ast.Constant)
        ):
            pins[target.id] = node.value.value
    return pins


def test_modal_model_sources_are_full_git_revisions():
    pins = _modal_pins()
    assert set(pins) == set(PIN_NAMES)
    for revision in pins.values():
        assert re.fullmatch(r"[0-9a-f]{40}", revision)


def test_optional_model_dependencies_use_deployment_revisions():
    pyproject = (INTEGRATION / "pyproject.toml").read_text()
    for revision in _modal_pins().values():
        assert f"@{revision}" in pyproject


def test_modal_app_hard_codes_no_home_directory():
    """The CI image must not bake a developer's home directory into paths
    that hosted tools return (frbus_summary and model_summary 'source')."""
    text = (INTEGRATION / "modal_app.py").read_text()
    assert not re.search(r"/(Users|home)/[A-Za-z0-9_.-]+", text)


def test_modal_image_pins_the_numerical_libraries():
    """Unpinned, an image rebuild could change numpy or scipy and move results."""
    text = (INTEGRATION / "modal_app.py").read_text()
    for package in ("numpy", "scipy", "pandas"):
        assert re.search(rf'"{package}==\d+\.\d+\.\d+"', text), package


def test_modal_image_pins_the_web_server_packages():
    """Unpinned, an image rebuild could change what serves the hosted tools."""
    text = (INTEGRATION / "modal_app.py").read_text()
    for package in ("mcp[cli]", "starlette", "sse-starlette", "uvicorn"):
        assert re.search(rf'"{re.escape(package)}==\d+\.\d+\.\d+"', text), package



@pytest.mark.parametrize("reason,fails", [
    ("Skipped: could not import 'us_hank': No module named 'us_hank'", True),
    ("Skipped: frbus with its packaged data is required", True),
    ("Skipped: policyengine_us is not installed", True),
    ("Skipped: define_uk not installed", False),
    ("Skipped: oguk not installed (local-only tool; excluded from Modal image)", False),
    ("Skipped: needs HUGGING_FACE_TOKEN for the UK population microdata", False),
    ("Skipped: set POLICYENGINE_MACRO_REMOTE_TESTS=1 to hit the live Modal deployment", False),
])
def test_a_missing_model_fails_where_models_are_required(reason, fails):
    from conftest import missing_model_skip

    assert missing_model_skip(reason) is fails
