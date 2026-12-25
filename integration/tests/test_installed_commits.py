"""The installed commit of each model package, and its check against the pins."""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

from policyengine_macro import capabilities, installed_commits as ic

INTEGRATION = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "check_installed_commits", INTEGRATION / "drift" / "check_installed_commits.py"
)
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

A, B = "a" * 40, "b" * 40


@pytest.fixture(autouse=True)
def fresh_cache():
    ic._cached.cache_clear()
    yield
    ic._cached.cache_clear()


def install(monkeypatch, direct_url):
    """Make every package look as if pip had written this direct_url.json."""
    text = direct_url if direct_url is None or isinstance(direct_url, str) else json.dumps(direct_url)

    class Distribution:
        def read_text(self, name):
            assert name == "direct_url.json"
            return text

    monkeypatch.setattr(ic.metadata, "distribution", lambda package: Distribution())


def checkout(tmp_path, head):
    folder = tmp_path / "a model"
    (folder / ".git").mkdir(parents=True)
    (folder / ".git" / "HEAD").write_text(head + "\n")
    return {"url": folder.as_uri(), "dir_info": {"editable": True}}


def test_a_detached_checkout_gives_its_head(monkeypatch, tmp_path):
    install(monkeypatch, checkout(tmp_path, A))
    record = ic.installed_commit("boe-svar")
    assert (record["commit"], record["found_by"]) == (A, "HEAD of the git checkout")
    assert "does not detect files edited afterwards" in record["note"]


def test_a_github_archive_gives_the_commit_in_its_url(monkeypatch):
    install(monkeypatch, {"url": f"https://github.com/PolicyEngine/us-hank-model/archive/{A}.tar.gz",
                          "archive_info": {"hash": "sha256=" + "c" * 64}})
    record = ic.installed_commit("us-hank")
    assert (record["commit"], record["found_by"]) == (A, "archive URL in direct_url.json")
    assert "named in the archive URL that pip was given" in record["note"]


def test_a_git_install_gives_its_commit_id(monkeypatch):
    install(monkeypatch, {"url": "https://github.com/x/y",
                          "vcs_info": {"vcs": "git", "requested_revision": B, "commit_id": A}})
    record = ic.installed_commit("frb-us")
    assert (record["commit"], record["found_by"]) == (A, "commit_id in direct_url.json")


@pytest.mark.parametrize("direct_url", [
    None,  # installed from a package index: no such file
    "not json",
    {"url": "file:///no/such/folder", "dir_info": {"editable": True}},
    {"url": "https://github.com/x/y/archive/refs/heads/main.tar.gz", "archive_info": {}},
    {"url": "https://github.com/x/y", "vcs_info": {"vcs": "git", "commit_id": "abc1234"}},
])
def test_what_cannot_be_read_is_unknown_and_never_the_pin(monkeypatch, direct_url):
    for name in ("OBR", "BOE", "FRB", "HANK"):
        monkeypatch.setenv(f"POLICYENGINE_MACRO_SOURCE_REVISION_{name}", B)
    install(monkeypatch, direct_url)
    for model in ic.PACKAGES:
        record = ic.installed_commit(model)
        assert (record["commit"], record["found_by"]) == ("unknown", "not found")


def test_a_branch_checkout_is_unknown(monkeypatch, tmp_path):
    install(monkeypatch, checkout(tmp_path, "ref: refs/heads/main"))
    assert ic.installed_commit("obr-macro")["commit"] == "unknown"


def test_a_package_that_is_not_installed_is_unknown(monkeypatch):
    def absent(package):
        raise ic.metadata.PackageNotFoundError(package)

    monkeypatch.setattr(ic.metadata, "distribution", absent)
    assert ic.installed_commit("obr-macro")["commit"] == "unknown"


def test_the_files_are_read_once(monkeypatch, tmp_path):
    record = checkout(tmp_path, A)
    install(monkeypatch, record)
    assert ic.installed_commit("boe-svar")["commit"] == A
    install(monkeypatch, None)
    assert ic.installed_commit("boe-svar")["commit"] == A


def test_get_model_status_reports_it_for_the_four_pinned_models(monkeypatch, tmp_path):
    install(monkeypatch, checkout(tmp_path, A))
    for model in capabilities.MODELS:
        status = capabilities.get_status(model)
        if model in ic.PACKAGES:
            assert status["installed_commit"]["commit"] == A
            assert status["installed_commit"]["package"] == status["package"]
        else:
            assert "installed_commit" not in status


def test_reading_it_imports_no_model():
    code = ("import sys\nfrom policyengine_macro import capabilities, installed_commits as ic\n"
            "for m in ic.PACKAGES: capabilities.get_status(m)\n"
            "print([m for m in ('obr_macro', 'boe_var', 'frbus', 'us_hank', 'sequence_jacobian')"
            " if m in sys.modules])")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.stdout.strip() == "[]", out.stdout + out.stderr


# --- the validation -----------------------------------------------------------

PINS = check.pinned_commits()


def statuses(**changed):
    records = {model: {"installed_commit": {"commit": pin}} for model, pin in PINS.items()}
    records.update({model.replace("_", "-"): value for model, value in changed.items()})
    return records


def test_the_check_covers_every_package_with_a_commit():
    assert set(PINS) == set(ic.PACKAGES)


def test_matching_commits_pass():
    assert check.problems(statuses(), PINS) == []


def test_a_different_commit_fails_and_names_both():
    (line,) = check.problems(statuses(boe_svar={"installed_commit": {"commit": A}}), PINS)
    assert "boe-svar" in line and A in line and PINS["boe-svar"] in line


@pytest.mark.parametrize("change", [lambda c: c[:7], lambda c: c[:39], str.upper])
def test_a_short_or_upper_case_commit_fails(change):
    pin = PINS["boe-svar"]
    assert change(pin) != pin
    (line,) = check.problems(statuses(boe_svar={"installed_commit": {"commit": change(pin)}}), PINS)
    assert change(pin) in line


@pytest.mark.parametrize("status", [
    ["not", "a", "dict"], "text", None,
    {"installed_commit": "a string"}, {"installed_commit": [A]},
])
def test_a_reply_of_another_shape_is_no_commit(monkeypatch, capsys, status):
    (line,) = check.problems(statuses(us_hank=status), PINS)
    assert "reports no installed commit" in line

    async def hosted(url, calls, timeout):
        return statuses(us_hank=status)

    monkeypatch.setattr(check.drift_check, "_hosted_calls", hosted)
    assert check.main([]) == 1
    assert "us-hank: None (None)" in capsys.readouterr().out


@pytest.mark.parametrize("status", [
    {"installed_commit": {"commit": "unknown"}},
    {"installed_commit": {"commit": ""}},
    {"installed_commit": None},
    {},  # a server from before this field existed
    {"__error__": "timed out"},
])
def test_a_missing_commit_fails(status):
    (line,) = check.problems(statuses(us_hank=status), PINS)
    assert line.startswith("us-hank:")


def test_a_model_the_server_never_answered_for_fails():
    records = statuses()
    del records["frb-us"]
    assert len(check.problems(records, PINS)) == 1


def test_a_pin_that_cannot_be_read_is_an_error():
    with pytest.raises(ValueError, match="obr-macro"):
        check.pinned_commits("dependencies = []")


@pytest.mark.parametrize("commit, code", [(None, 0), (A, 1), ("unknown", 1)])
def test_the_exit_code_and_the_redeploy_hint(monkeypatch, capsys, commit, code):
    async def hosted(url, calls, timeout):
        assert {c["tool"] for c in calls} == {"get_model_status"}
        return {c["id"]: {"installed_commit": {"commit": commit or PINS[c["id"]]}} for c in calls}

    monkeypatch.setattr(check.drift_check, "_hosted_calls", hosted)
    assert check.main([]) == code
    assert ("redeploy may still be running" in capsys.readouterr().out) == bool(code)


def test_the_deployment_validation_runs_the_check():
    text = (INTEGRATION.parent / ".github" / "workflows" / "validate-deployment.yml").read_text()
    assert "run: python integration/drift/check_installed_commits.py" in text
    assert "        id: deps\n" in text
    # The commit that was deployed: newest main may already have other pins.
    assert "ref: ${{ github.event.workflow_run.head_sha || github.sha }}" in text
    assert "if: ${{ !cancelled() && steps.deps.outcome == 'success' }}" in text


def test_the_image_build_fails_when_a_checkout_is_not_the_pin():
    text = (INTEGRATION / "modal_app.py").read_text()
    last = text[text.index("certifi>="):text.index("app = modal.App")]
    assert '.git/HEAD)" = ' in last
    for name in ("OBR", "BOE", "FRB"):
        assert f"({name}_REPO, {name}_REVISION)" in last
