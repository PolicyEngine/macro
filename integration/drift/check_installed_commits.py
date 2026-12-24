"""Fail when the hosted server runs a model commit other than the pinned one.

    python integration/drift/check_installed_commits.py

Asks the server's get_model_status which commit of each model package is
installed and compares it with integration/pyproject.toml. A commit the server
cannot read, or does not report, is a failure and never a pass. Needs the
network and the ``mcp`` package; the model packages are not needed.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import drift_check  # noqa: E402

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"
REPOSITORIES = {
    "obr-macro": "PolicyEngine/obr-macroeconomic-model",
    "boe-svar": "PolicyEngine/boe-var-model",
    "frb-us": "PolicyEngine/us-frb-model",
    "us-hank": "PolicyEngine/us-hank-model",
}
REDEPLOY = (
    "If a pin was merged in the last few minutes, a redeploy may still be running: "
    "check the 'Deploy MCP server to Modal' workflow, then run this again."
)


def pinned_commits(text: str | None = None) -> dict[str, str]:
    """model id -> commit in pyproject.toml. A missing pin is an error."""
    text = PYPROJECT.read_text() if text is None else text
    pins = {}
    for model, repository in REPOSITORIES.items():
        found = re.findall(re.escape(f"github.com/{repository}@") + r"([0-9a-f]{40})\b", text)
        if len(set(found)) != 1:
            raise ValueError(f"{model}: expected one pinned commit, found {found}")
        pins[model] = found[0]
    return pins


def _dict(value) -> dict:
    """The value if it is a dict, else {}, which reads as "no commit"."""
    return value if isinstance(value, dict) else {}


def problems(statuses: dict[str, dict], pins: dict[str, str]) -> list[str]:
    """One line for each model that is not shown to run its pinned commit."""
    out = []
    for model, pin in pins.items():
        status = _dict(statuses.get(model))
        record = _dict(status.get("installed_commit"))
        commit = record.get("commit")
        if "__error__" in status:
            out.append(f"{model}: get_model_status failed: {status['__error__']}")
        elif not commit:
            out.append(f"{model}: the server reports no installed commit; pinned {pin}")
        elif commit == "unknown":
            out.append(f"{model}: the server cannot read its installed commit; pinned {pin}")
        elif commit != pin:
            out.append(f"{model}: the server runs {commit}, pinned {pin}")
    return out


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default=os.environ.get(
        "POLICYENGINE_MACRO_REMOTE_URL", drift_check.DEFAULT_URL))
    url = parser.parse_args(argv).url
    import anyio

    pins = pinned_commits()
    calls = [{"id": model, "tool": "get_model_status", "args": {"model_id": model}}
             for model in pins]
    statuses = anyio.run(drift_check._hosted_calls, url, calls, 120)
    for model in pins:
        record = _dict(_dict(statuses.get(model)).get("installed_commit"))
        print(f"{model}: {record.get('commit')} ({record.get('found_by')})")
    failed = problems(statuses, pins)
    if failed:
        print("::error::The hosted server is not shown to run the pinned models.")
        print("\n".join(failed + [REDEPLOY]))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
